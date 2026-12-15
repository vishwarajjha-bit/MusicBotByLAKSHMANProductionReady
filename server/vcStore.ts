import crypto from 'node:crypto';
import https from 'node:https';
import type { WebSocket } from 'ws';
import { hasTelegramVcManageRight, verifyTelegramInitData } from './telegramAuth';

export interface VcTrackItem {
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  requestedBy: string;
  streamType?: 'audio' | 'video';
  pending?: boolean;
  downloading?: boolean;
}

export type VcRepeatMode = 'off' | 'one' | 'all';

export type VcFxMode = 'normal' | 'slowed' | 'bass' | 'nightcore' | '8d';

export interface VcSleepTimer {
  mode: 'time' | 'songs';
  remainingSeconds?: number | null;
  remainingSongs?: number | null;
}

const VALID_FX_MODES = new Set<VcFxMode>(['normal', 'slowed', 'bass', 'nightcore', '8d']);

export function normalizeVcFxMode(raw: unknown): VcFxMode {
  const key = String(raw || 'normal')
    .trim()
    .toLowerCase()
    .replace(/[\s_-]+/g, '');
  if (key === 'slowed' || key === 'slowedreverb' || key === 'lofi' || key === 'reverb') return 'slowed';
  if (key === 'bass' || key === 'bassboost') return 'bass';
  if (key === 'nightcore' || key === 'nc') return 'nightcore';
  if (key === '8d' || key === 'spatial') return '8d';
  return VALID_FX_MODES.has(key as VcFxMode) ? (key as VcFxMode) : 'normal';
}

export function parseOptimisticSleepSpec(raw: unknown): VcSleepTimer | null {
  const spec = String(raw || '').trim().toLowerCase();
  if (!spec || ['off', 'stop', 'cancel', 'clear', 'none', '0'].includes(spec)) {
    return null;
  }
  const songMatch = /^(\d{1,2})\s*(s|song|songs|track|tracks)$/.exec(spec);
  if (songMatch) {
    const songs = Math.max(1, Math.min(25, Number(songMatch[1])));
    return { mode: 'songs', remainingSongs: songs, remainingSeconds: null };
  }
  const hourMatch = /^(\d{1,2})\s*(h|hr|hrs|hour|hours)$/.exec(spec);
  if (hourMatch) {
    const mins = Math.max(1, Math.min(240, Number(hourMatch[1]) * 60));
    return { mode: 'time', remainingSeconds: mins * 60, remainingSongs: null };
  }
  const minMatch = /^(\d{1,3})\s*(m|min|mins|minute|minutes)?$/.exec(spec);
  if (minMatch) {
    const mins = Math.max(1, Math.min(240, Number(minMatch[1])));
    return { mode: 'time', remainingSeconds: mins * 60, remainingSongs: null };
  }
  return null;
}

export interface VcCommand {
  id: string;
  chatId: string;
  action:
    | 'play'
    | 'play_next'
    | 'pause'
    | 'resume'
    | 'skip'
    | 'replay'
    | 'stop'
    | 'seek'
    | 'speed'
    | 'set_fx'
    | 'set_sleep'
    | 'loop'
    | 'repeat'
    | 'autoplay'
    | 'shuffle'
    | 'remove_queue'
    | 'reorder_queue'
    | 'jump_queue'
    | 'enqueue'
    | 'enqueue_playlist';
  payload?: Record<string, unknown>;
  issuedBy: string;
  issuedByUserId?: number;
  createdAt: number;
}

export interface GroupVcSession {
  chatId: string;
  groupTitle: string;
  isPlaying: boolean;
  progress: number;
  duration: number;
  speed: number;
  fxMode: VcFxMode;
  sleepTimer: VcSleepTimer | null;
  loop: number;
  autoplay: boolean;
  repeatMode: VcRepeatMode;
  videoMode: boolean;
  listenersCount?: number;
  currentTrack: VcTrackItem | null;
  queue: VcTrackItem[];
  adminIds: number[];
  updatedAt: number;
  source: 'bot' | 'sandbox';
}

interface PendingEnqueueEntry {
  track: VcTrackItem;
  action: 'enqueue' | 'play_next';
  expiresAt: number;
}

const PENDING_ENQUEUE_TTL_MS = 25_000;

const sessions = new Map<string, GroupVcSession>();
const pendingCommands = new Map<string, VcCommand[]>();
const pendingEnqueues = new Map<string, PendingEnqueueEntry[]>();
const roomSockets = new Map<string, Set<WebSocket>>();
const botSockets = new Set<WebSocket>();
const adminCache = new Map<string, { isAdmin: boolean; checkedAt: number }>();

function prunePendingEnqueues(chatId: string, nowMs = Date.now()): PendingEnqueueEntry[] {
  const entries = pendingEnqueues.get(chatId);
  if (!entries || entries.length === 0) return [];
  const active = entries.filter((entry) => entry.expiresAt > nowMs);
  if (active.length === 0) {
    pendingEnqueues.delete(chatId);
    return [];
  }
  if (active.length !== entries.length) {
    pendingEnqueues.set(chatId, active);
  }
  return active;
}

function removeOnePendingEnqueue(chatId: string, vidid?: string | null): void {
  if (!vidid) return;
  const entries = prunePendingEnqueues(chatId);
  if (entries.length === 0) return;
  const idx = entries.findIndex((entry) => entry.track.vidid === vidid);
  if (idx < 0) return;
  const updated = entries.filter((_, i) => i !== idx);
  if (updated.length === 0) {
    pendingEnqueues.delete(chatId);
  } else {
    pendingEnqueues.set(chatId, updated);
  }
}

const SESSION_SECRET = process.env.BOT_BRIDGE_SECRET || crypto.randomBytes(32).toString('hex');

export function getBridgeSecret(): string {
  return process.env.BOT_BRIDGE_SECRET || SESSION_SECRET;
}

export function isBridgeSecretValid(provided?: string | null): boolean {
  const expected = process.env.BOT_BRIDGE_SECRET;
  if (!expected) return false;
  if (!provided || typeof provided !== 'string') return false;
  const a = Buffer.from(provided, 'utf8');
  const b = Buffer.from(expected, 'utf8');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

export const STALE_BOT_VC_TIMEOUT_MS = 25_000;

export function expireStaleBotSession(
  session: GroupVcSession,
  nowMs = Date.now(),
  staleTimeoutMs = STALE_BOT_VC_TIMEOUT_MS
): { session: GroupVcSession; expired: boolean } {
  if (session.source !== 'bot' || !session.isPlaying || !session.currentTrack) {
    return { session, expired: false };
  }
  const idleMs = nowMs - session.updatedAt;
  if (idleMs <= staleTimeoutMs) {
    return { session, expired: false };
  }
  return {
    expired: true,
    session: {
      ...session,
      isPlaying: false,
      progress: 0,
      duration: 0,
      fxMode: 'normal',
      sleepTimer: null,
      autoplay: false,
      currentTrack: null,
      queue: [],
      updatedAt: nowMs,
    },
  };
}

export function computeLiveProgress(session: GroupVcSession, nowMs = Date.now()): GroupVcSession {
  const { session: checked } = expireStaleBotSession(session, nowMs);
  if (!checked.isPlaying || !checked.currentTrack) return checked;
  const elapsed = (nowMs - checked.updatedAt) / 1000;
  if (elapsed <= 0.5) return checked;
  const nextProgress = Math.min(
    checked.duration || checked.currentTrack.duration || 0,
    Math.max(0, Math.floor(checked.progress + elapsed * checked.speed))
  );
  return {
    ...checked,
    progress: nextProgress,
  };
}

export function sweepStaleVcSessions(nowMs = Date.now()): string[] {
  const expiredChatIds: string[] = [];
  for (const [chatId, session] of sessions.entries()) {
    const { session: next, expired } = expireStaleBotSession(session, nowMs);
    if (expired) {
      sessions.set(chatId, next);
      broadcastRoomState(chatId, next);
      expiredChatIds.push(chatId);
    }
  }
  return expiredChatIds;
}

const staleVcSweeper = setInterval(() => {
  sweepStaleVcSessions();
}, 5_000);
staleVcSweeper.unref();

export function upsertBotVcState(payload: {
  chatId: string;
  groupTitle?: string;
  isPlaying?: boolean;
  progress?: number;
  duration?: number;
  speed?: number;
  fxMode?: VcFxMode | string;
  sleepTimer?: VcSleepTimer | null;
  loop?: number;
  autoplay?: boolean;
  repeatMode?: VcRepeatMode;
  videoMode?: boolean;
  listenersCount?: number;
  currentTrack?: VcTrackItem | null;
  queue?: VcTrackItem[];
  adminIds?: number[];
  source?: 'bot' | 'sandbox';
}): GroupVcSession {
  const chatId = String(payload.chatId);
  const existing = sessions.get(chatId);
  const nextRepeat: VcRepeatMode =
    payload.repeatMode && ['off', 'one', 'all'].includes(payload.repeatMode)
      ? payload.repeatMode
      : existing?.repeatMode || 'off';
  const isIdleSync = payload.currentTrack === null;
  if (isIdleSync) {
    pendingEnqueues.delete(chatId);
  }
  const pendingForChat = pendingCommands.get(chatId);
  const hasPendingQueueEdit = Boolean(
    pendingForChat?.some((c) => c.action === 'remove_queue' || c.action === 'reorder_queue')
  );
  let resolvedQueue: VcTrackItem[] =
    hasPendingQueueEdit && existing
      ? existing.queue
      : Array.isArray(payload.queue)
        ? payload.queue
        : existing?.queue ?? [];

  if (!isIdleSync && !hasPendingQueueEdit && Array.isArray(payload.queue)) {
    const activePending = prunePendingEnqueues(chatId);
    if (activePending.length > 0) {
      const botQueueVidIds = new Set(payload.queue.map((item) => item.vidid).filter(Boolean));
      const botCurrentVidId = payload.currentTrack?.vidid || null;
      const stillPending: PendingEnqueueEntry[] = [];
      for (const entry of activePending) {
        const vid = entry.track.vidid;
        const confirmedInBot = Boolean(vid && (botQueueVidIds.has(vid) || botCurrentVidId === vid));
        if (!confirmedInBot) {
          stillPending.push(entry);
        }
      }
      if (stillPending.length === 0) {
        pendingEnqueues.delete(chatId);
      } else {
        pendingEnqueues.set(chatId, stillPending);
        const frontItems = stillPending
          .filter((e) => e.action === 'play_next')
          .map((e) => e.track);
        const backItems = stillPending
          .filter((e) => e.action === 'enqueue')
          .map((e) => e.track);
        resolvedQueue = [...frontItems, ...resolvedQueue, ...backItems];
      }
    }
  }
  const nextFxMode: VcFxMode =
    payload.fxMode !== undefined
      ? normalizeVcFxMode(payload.fxMode)
      : isIdleSync
        ? 'normal'
        : existing?.fxMode ?? 'normal';
  const nextSleepTimer: VcSleepTimer | null =
    payload.sleepTimer !== undefined
      ? payload.sleepTimer
      : isIdleSync
        ? null
        : existing?.sleepTimer ?? null;
  const nextListenersCount =
    typeof payload.listenersCount === 'number' && Number.isFinite(payload.listenersCount)
      ? Math.max(0, Math.floor(payload.listenersCount))
      : isIdleSync
        ? 0
        : existing?.listenersCount;
  const next: GroupVcSession = {
    chatId,
    groupTitle: payload.groupTitle || existing?.groupTitle || `Group ${chatId}`,
    isPlaying: payload.isPlaying ?? existing?.isPlaying ?? false,
    progress: typeof payload.progress === 'number' ? payload.progress : existing?.progress ?? 0,
    duration: typeof payload.duration === 'number' ? payload.duration : existing?.duration ?? 0,
    speed: typeof payload.speed === 'number' ? payload.speed : existing?.speed ?? 1,
    fxMode: nextFxMode,
    sleepTimer: nextSleepTimer,
    loop: typeof payload.loop === 'number' ? payload.loop : existing?.loop ?? 0,
    autoplay:
      typeof payload.autoplay === 'boolean'
        ? payload.autoplay
        : isIdleSync
          ? false
          : existing?.autoplay ?? false,
    repeatMode: nextRepeat,
    videoMode: payload.videoMode ?? existing?.videoMode ?? false,
    listenersCount: nextListenersCount,
    currentTrack: payload.currentTrack !== undefined ? payload.currentTrack : existing?.currentTrack ?? null,
    queue: resolvedQueue,
    adminIds: Array.isArray(payload.adminIds) ? payload.adminIds : existing?.adminIds ?? [],
    updatedAt: Date.now(),
    source: payload.source || existing?.source || 'bot',
  };
  sessions.set(chatId, next);
  broadcastRoomState(chatId, next);
  return next;
}

export function getGroupVcSession(chatId: string): GroupVcSession | null {
  const key = String(chatId);
  const s = sessions.get(key);
  if (!s) return null;
  const { session: checked, expired } = expireStaleBotSession(s);
  if (expired) {
    sessions.set(key, checked);
    broadcastRoomState(key, checked);
    return checked;
  }
  return computeLiveProgress(checked);
}

export function listActiveVcRooms(): Array<{
  chatId: string;
  groupTitle: string;
  isPlaying: boolean;
  trackTitle: string;
  queueCount: number;
  source: 'bot' | 'sandbox';
}> {
  return Array.from(sessions.values()).map((s) => ({
    chatId: s.chatId,
    groupTitle: s.groupTitle,
    isPlaying: s.isPlaying,
    trackTitle: s.currentTrack?.title || 'No active track',
    queueCount: s.queue.length,
    source: s.source,
  }));
}

interface TelegramGetChatMemberResult {
  ok?: boolean;
  result?: { status?: string; can_manage_video_chats?: boolean };
  description?: string;
}

function httpsGetJsonIpv4(urlStr: string, timeoutMs = 5000): Promise<TelegramGetChatMemberResult> {
  return new Promise((resolve, reject) => {
    const req = https.get(
      urlStr,
      {
        family: 4,
        timeout: timeoutMs,
        headers: { Accept: 'application/json' },
      },
      (res) => {
        let raw = '';
        res.setEncoding('utf8');
        res.on('data', (chunk) => {
          raw += chunk;
        });
        res.on('end', () => {
          try {
            resolve(JSON.parse(raw) as TelegramGetChatMemberResult);
          } catch (err) {
            reject(err);
          }
        });
      }
    );
    req.on('timeout', () => {
      req.destroy(new Error('Telegram API request timed out'));
    });
    req.on('error', reject);
  });
}

async function queryTelegramChatMember(
  botToken: string,
  chatId: string,
  userId: number
): Promise<TelegramGetChatMemberResult> {
  const url = `https://api.telegram.org/bot${encodeURIComponent(botToken)}/getChatMember?chat_id=${encodeURIComponent(chatId)}&user_id=${encodeURIComponent(String(userId))}`;
  let lastError: unknown;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      return await httpsGetJsonIpv4(url, 5000);
    } catch (ipv4Err) {
      lastError = ipv4Err;
      try {
        const resp = await fetch(url, { signal: AbortSignal.timeout(5000) });
        return (await resp.json()) as TelegramGetChatMemberResult;
      } catch (fetchErr) {
        lastError = fetchErr;
      }
    }
    if (attempt === 0) {
      await new Promise((r) => setTimeout(r, 350));
    }
  }
  throw lastError instanceof Error ? lastError : new Error('Telegram API unreachable');
}

export async function verifyGroupAdminAccess(params: {
  chatId: string;
  initData?: string;
}): Promise<{
  authorized: boolean;
  canEnqueue: boolean;
  role: 'admin' | 'member' | 'guest';
  userId?: number;
  userName?: string;
  networkFallback?: boolean;
  reason?: string;
}> {
  const botToken = process.env.BOT_TOKEN?.trim() || '';
  const chatId = String(params.chatId);
  const session = sessions.get(chatId);

  if (!botToken) {
    return {
      authorized: false,
      canEnqueue: false,
      role: 'guest',
      reason: 'BOT_TOKEN is not configured on the server; Telegram admin verification is locked.',
    };
  }

  const verified = verifyTelegramInitData(params.initData || '', botToken);
  if (!verified.valid || !verified.user?.id) {
    return {
      authorized: false,
      canEnqueue: false,
      role: 'guest',
      reason: verified.reason || 'Open this group controller from Telegram to verify your identity.',
    };
  }

  const userId = verified.user.id;
  const userName = verified.user.first_name || verified.user.username || `User ${userId}`;
  const configuredOwnerId = Number(process.env.OWNER_ID || 0);

  if ((configuredOwnerId > 0 && userId === configuredOwnerId) || session?.adminIds.includes(userId)) {
    return { authorized: true, canEnqueue: true, role: 'admin', userId, userName };
  }

  const cacheKey = `${chatId}:${userId}`;
  const cached = adminCache.get(cacheKey);
  const now = Date.now();
  const ttlMs = cached?.isAdmin ? 3 * 60_000 : 30_000;
  if (cached && now - cached.checkedAt < ttlMs) {
    return {
      authorized: cached.isAdmin,
      canEnqueue: true,
      role: cached.isAdmin ? 'admin' : 'member',
      userId,
      userName,
      reason: cached.isAdmin
        ? undefined
        : 'Only group admins with Manage Video Chats permission can control this Voice Chat, but you can search and add songs to the queue.',
    };
  }

  try {
    const json = await queryTelegramChatMember(botToken, chatId, userId);
    const isAdmin = Boolean(json.ok && hasTelegramVcManageRight(json.result));
    adminCache.set(cacheKey, { isAdmin, checkedAt: Date.now() });
    if (isAdmin && session && !session.adminIds.includes(userId)) {
      session.adminIds = [...session.adminIds, userId];
    }
    return {
      authorized: isAdmin,
      canEnqueue: true,
      role: isAdmin ? 'admin' : 'member',
      userId,
      userName,
      reason: isAdmin
        ? undefined
        : 'Only group admins with Manage Video Chats permission can control this Voice Chat, but you can search and add songs to the queue.',
    };
  } catch {
    // Graceful stale-cache fallback if admin was previously verified
    if (cached?.isAdmin) {
      return { authorized: true, canEnqueue: true, role: 'admin', userId, userName };
    }
    return {
      authorized: false,
      canEnqueue: true,
      role: 'member',
      userId,
      userName,
      networkFallback: true,
      reason:
        'Telegram admin check timed out. Tap Retry Admin Check if you are an admin, or add songs to the queue below.',
    };
  }
}

export function applyVcControlAndEnqueue(params: {
  chatId: string;
  action: VcCommand['action'];
  payload?: Record<string, unknown>;
  issuedBy: string;
  issuedByUserId?: number;
}): { session: GroupVcSession; command: VcCommand } {
  const chatId = String(params.chatId);
  const current = computeLiveProgress(
    sessions.get(chatId) ||
      upsertBotVcState({
        chatId,
        groupTitle: `Group ${chatId}`,
        currentTrack: null,
        queue: [],
      })
  );

  const next: GroupVcSession = { ...current, updatedAt: Date.now() };
  const p = params.payload || {};

  switch (params.action) {
    case 'pause':
      next.isPlaying = false;
      break;
    case 'resume':
      next.isPlaying = true;
      break;
    case 'replay':
      next.progress = 0;
      next.isPlaying = true;
      break;
    case 'stop':
      pendingEnqueues.delete(chatId);
      next.isPlaying = false;
      next.progress = 0;
      next.fxMode = 'normal';
      next.sleepTimer = null;
      next.autoplay = false;
      next.videoMode = false;
      next.currentTrack = null;
      next.queue = [];
      break;
    case 'seek': {
      const sec = Number(p.seconds ?? 0);
      if (Number.isFinite(sec)) {
        next.progress = Math.max(0, Math.min(next.duration || 3600, Math.floor(sec)));
      }
      break;
    }
    case 'speed': {
      const spd = Number(p.speed ?? 1);
      if (Number.isFinite(spd) && spd >= 0.5 && spd <= 2.0) {
        next.speed = spd;
      }
      break;
    }
    case 'set_fx': {
      next.fxMode = normalizeVcFxMode(p.fxMode ?? p.fx ?? 'normal');
      break;
    }
    case 'set_sleep': {
      next.sleepTimer = parseOptimisticSleepSpec(p.spec);
      break;
    }
    case 'loop': {
      const lp = Number(p.loop ?? 0);
      if (Number.isFinite(lp) && lp >= 0 && lp <= 10) {
        next.loop = Math.floor(lp);
      }
      break;
    }
    case 'autoplay':
      next.autoplay = Boolean(p.enabled ?? !next.autoplay);
      break;
    case 'repeat': {
      const mode = p.mode as VcRepeatMode | undefined;
      if (mode && ['off', 'one', 'all'].includes(mode)) {
        next.repeatMode = mode;
      } else {
        next.repeatMode =
          next.repeatMode === 'off' ? 'all' : next.repeatMode === 'all' ? 'one' : 'off';
      }
      if (next.repeatMode === 'off') next.loop = 0;
      break;
    }
    case 'skip': {
      if (next.repeatMode === 'all' && next.currentTrack) {
        next.queue = [...next.queue, next.currentTrack];
      }
      if (next.queue.length > 0) {
        const [first, ...rest] = next.queue;
        removeOnePendingEnqueue(chatId, first.vidid);
        next.currentTrack = first;
        next.duration = first.duration;
        next.progress = 0;
        next.videoMode = first.streamType === 'video';
        next.queue = rest;
        next.isPlaying = true;
      } else {
        next.isPlaying = false;
        next.progress = 0;
        if (!next.autoplay) {
          next.currentTrack = null;
          next.duration = 0;
          next.videoMode = false;
        }
      }
      break;
    }
    case 'jump_queue': {
      const rawIdx = p.index;
      const parsedIdx = rawIdx === undefined || rawIdx === null ? -1 : Number(rawIdx);
      const expectedVidid = typeof p.vidid === 'string' && p.vidid.trim() ? p.vidid.trim() : null;
      let idx = Number.isInteger(parsedIdx) && parsedIdx >= 0 && parsedIdx < next.queue.length ? parsedIdx : -1;
      if (expectedVidid && (idx < 0 || next.queue[idx]?.vidid !== expectedVidid)) {
        const byVid = next.queue.findIndex((item) => item.vidid === expectedVidid);
        if (byVid >= 0) idx = byVid;
      }
      if (idx >= 0 && idx < next.queue.length) {
        const target = next.queue[idx];
        removeOnePendingEnqueue(chatId, target.vidid);
        next.currentTrack = target;
        next.duration = target.duration;
        next.progress = 0;
        next.videoMode = target.streamType === 'video';
        next.queue = next.queue.filter((_, i) => i !== idx);
        next.isPlaying = true;
      }
      break;
    }
    case 'remove_queue': {
      const rawIdx = p.index;
      const parsedIdx = rawIdx === undefined || rawIdx === null ? -1 : Number(rawIdx);
      const expectedVidid = typeof p.vidid === 'string' && p.vidid.trim() ? p.vidid.trim() : null;
      let idx = Number.isInteger(parsedIdx) && parsedIdx >= 0 && parsedIdx < next.queue.length ? parsedIdx : -1;
      if (expectedVidid && (idx < 0 || next.queue[idx]?.vidid !== expectedVidid)) {
        const byVid = next.queue.findIndex((item) => item.vidid === expectedVidid);
        if (byVid >= 0) idx = byVid;
      }
      if (idx >= 0 && idx < next.queue.length) {
        removeOnePendingEnqueue(chatId, next.queue[idx]?.vidid || expectedVidid);
        next.queue = next.queue.filter((_, i) => i !== idx);
      } else if (expectedVidid) {
        removeOnePendingEnqueue(chatId, expectedVidid);
      }
      break;
    }
    case 'reorder_queue': {
      const fromIndex = p.fromIndex === undefined || p.fromIndex === null ? -1 : Number(p.fromIndex);
      const toIndex = p.toIndex === undefined || p.toIndex === null ? -1 : Number(p.toIndex);
      if (
        Number.isInteger(fromIndex) &&
        Number.isInteger(toIndex) &&
        fromIndex >= 0 &&
        fromIndex < next.queue.length &&
        toIndex >= 0 &&
        toIndex < next.queue.length &&
        fromIndex !== toIndex
      ) {
        const copy = [...next.queue];
        const [moved] = copy.splice(fromIndex, 1);
        copy.splice(toIndex, 0, moved);
        next.queue = copy;
      }
      break;
    }
    case 'shuffle': {
      const copy = [...next.queue];
      for (let i = copy.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [copy[i], copy[j]] = [copy[j], copy[i]];
      }
      next.queue = copy;
      break;
    }
    case 'play_next': {
      const rawTrack = p.track as VcTrackItem | undefined;
      if (rawTrack && rawTrack.title) {
        const track: VcTrackItem = {
          ...rawTrack,
          requestedBy: rawTrack.requestedBy || params.issuedBy,
          streamType: rawTrack.streamType === 'video' ? 'video' : 'audio',
        };
        if (!next.currentTrack) {
          next.currentTrack = track;
          next.duration = track.duration || 210;
          next.progress = 0;
          next.videoMode = track.streamType === 'video';
          next.isPlaying = true;
        } else {
          const queuedTrack: VcTrackItem = { ...track, pending: true, downloading: true };
          next.queue = [queuedTrack, ...next.queue];
          const existingPending = prunePendingEnqueues(chatId);
          pendingEnqueues.set(chatId, [
            {
              track: queuedTrack,
              action: 'play_next',
              expiresAt: Date.now() + PENDING_ENQUEUE_TTL_MS,
            },
            ...existingPending,
          ]);
        }
      }
      break;
    }
    case 'enqueue':
    case 'play': {
      const rawTrack = p.track as VcTrackItem | undefined;
      if (rawTrack && rawTrack.title) {
        const track: VcTrackItem = {
          ...rawTrack,
          requestedBy: rawTrack.requestedBy || params.issuedBy,
          streamType: rawTrack.streamType === 'video' ? 'video' : 'audio',
        };
        if (params.action === 'play' || !next.currentTrack) {
          next.currentTrack = track;
          next.duration = track.duration || 210;
          next.progress = 0;
          next.videoMode = track.streamType === 'video';
          next.isPlaying = true;
        } else {
          const queuedTrack: VcTrackItem = { ...track, pending: true, downloading: true };
          next.queue = [...next.queue, queuedTrack];
          const existingPending = prunePendingEnqueues(chatId);
          pendingEnqueues.set(chatId, [
            ...existingPending,
            {
              track: queuedTrack,
              action: 'enqueue',
              expiresAt: Date.now() + PENDING_ENQUEUE_TTL_MS,
            },
          ]);
        }
      }
      break;
    }
    case 'enqueue_playlist': {
      const rawTracks = Array.isArray(p.tracks) ? (p.tracks as VcTrackItem[]) : [];
      const sanitized = rawTracks
        .filter((t) => Boolean(t && t.title))
        .slice(0, 50)
        .map((t) => ({
          ...t,
          requestedBy: t.requestedBy || params.issuedBy,
          streamType: (t.streamType === 'video' ? 'video' : 'audio') as 'audio' | 'video',
        }));
      if (sanitized.length > 0) {
        if (!next.currentTrack) {
          const [first, ...rest] = sanitized;
          const restPending = rest.map((t) => ({ ...t, pending: true, downloading: true }));
          next.currentTrack = first;
          next.duration = first.duration || 210;
          next.progress = 0;
          next.videoMode = first.streamType === 'video';
          next.isPlaying = true;
          next.queue = [...next.queue, ...restPending];
          if (restPending.length > 0) {
            const existingPending = prunePendingEnqueues(chatId);
            const expiresAt = Date.now() + PENDING_ENQUEUE_TTL_MS;
            pendingEnqueues.set(chatId, [
              ...existingPending,
              ...restPending.map((track) => ({
                track,
                action: 'enqueue' as const,
                expiresAt,
              })),
            ]);
          }
        } else {
          const allPending = sanitized.map((t) => ({ ...t, pending: true, downloading: true }));
          next.queue = [...next.queue, ...allPending];
          const existingPending = prunePendingEnqueues(chatId);
          const expiresAt = Date.now() + PENDING_ENQUEUE_TTL_MS;
          pendingEnqueues.set(chatId, [
            ...existingPending,
            ...allPending.map((track) => ({
              track,
              action: 'enqueue' as const,
              expiresAt,
            })),
          ]);
        }
      }
      break;
    }
  }

  sessions.set(chatId, next);

  const command: VcCommand = {
    id: crypto.randomUUID(),
    chatId,
    action: params.action,
    payload: p,
    issuedBy: params.issuedBy,
    issuedByUserId: params.issuedByUserId,
    createdAt: Date.now(),
  };

  const existingQueue = pendingCommands.get(chatId) || [];
  pendingCommands.set(chatId, [...existingQueue.slice(-49), command]);

  broadcastRoomState(chatId, next);
  broadcastBotCommand(command);

  return { session: next, command };
}

export function drainPendingCommands(): VcCommand[] {
  const all: VcCommand[] = [];
  for (const [, cmds] of pendingCommands.entries()) {
    all.push(...cmds);
  }
  pendingCommands.clear();
  return all;
}

export function subscribeRoomSocket(chatId: string, ws: WebSocket): void {
  const key = String(chatId);
  let set = roomSockets.get(key);
  if (!set) {
    set = new Set();
    roomSockets.set(key, set);
  }
  set.add(ws);
}

export function unsubscribeSocket(ws: WebSocket): void {
  botSockets.delete(ws);
  for (const [key, set] of roomSockets.entries()) {
    set.delete(ws);
    if (set.size === 0) roomSockets.delete(key);
  }
}

export function registerBotSocket(ws: WebSocket): void {
  botSockets.add(ws);
}

export function broadcastRoomState(chatId: string, session: GroupVcSession): void {
  const set = roomSockets.get(String(chatId));
  if (!set) return;
  const msg = JSON.stringify({ event: 'vc:state', chatId: String(chatId), session });
  for (const client of set) {
    if (client.readyState === 1) {
      client.send(msg);
    }
  }
}

function broadcastBotCommand(command: VcCommand): void {
  if (botSockets.size === 0) return;
  const msg = JSON.stringify({ event: 'vc:command', command });
  for (const bot of botSockets) {
    if (bot.readyState === 1) {
      bot.send(msg);
    }
  }
}
