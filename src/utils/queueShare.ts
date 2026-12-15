import type { GroupVcSession, Track } from '../types/music';
import { mapRemoteItemToTrack } from './playerLogic';

export interface ShareableQueueTrack {
  id: string;
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  streamType?: 'audio' | 'video';
}

export interface SharedQueueSnapshot {
  shareId: string;
  title: string;
  createdBy: string;
  mode: 'personal' | 'vc';
  createdAt: number;
  tracks: ShareableQueueTrack[];
}

export interface QueueDeepLinkBundle {
  primaryLink: string;
  botDeepLink: string | null;
  miniAppDeepLink: string | null;
  webDeepLink: string;
  telegramShareUrl: string;
  inviteText: string;
  botUsername: string;
  startParam: string;
}

const YT_ID_RE = /^[A-Za-z0-9_-]{11}$/;
const SHARE_ID_RE = /^[A-Za-z0-9_-]{6,32}$/;

export function normalizeBotUsername(raw?: string | null): string {
  return String(raw || '')
    .trim()
    .replace(/^https?:\/\/t\.me\//i, '')
    .replace(/^@+/, '')
    .replace(/[^A-Za-z0-9_]/g, '');
}

export function extractYouTubeId(raw?: string | null): string {
  const value = String(raw || '').trim();
  if (!value) return '';
  if (YT_ID_RE.test(value)) return value;
  if (value.startsWith('yt-') && YT_ID_RE.test(value.slice(3))) {
    return value.slice(3);
  }
  const match = /(?:v=|youtu\.be\/|shorts\/|embed\/|live\/)([A-Za-z0-9_-]{11})/.exec(value);
  return match ? match[1] : '';
}

/**
 * Extract the exact ordered playlist for sharing from either Group VC mode
 * (`[currentTrack, ...vcSession.queue]`) or Personal Soundstage mode (`queue`).
 */
export function extractShareableQueueTracks(params: {
  isVcMode: boolean;
  vcSession: GroupVcSession | null;
  currentTrack: Track;
  queue: Track[];
  maxTracks?: number;
}): ShareableQueueTrack[] {
  const limit = Math.max(1, Math.min(50, params.maxTracks ?? 30));
  const items: ShareableQueueTrack[] = [];

  if (params.isVcMode && params.vcSession) {
    const rawVcList = [
      ...(params.vcSession.currentTrack ? [params.vcSession.currentTrack] : []),
      ...(params.vcSession.queue || []),
    ];
    for (const item of rawVcList) {
      if (items.length >= limit) break;
      const vid = extractYouTubeId(item.vidid) || String(item.vidid || '').trim();
      const title = String(item.title || '').trim();
      if (!title) continue;
      items.push({
        id: vid ? `yt-${vid}` : `vc-${items.length + 1}`,
        vidid: vid || `track-${items.length + 1}`,
        title: title.slice(0, 140),
        artist: String(item.artist || item.requestedBy || 'Ondine').trim().slice(0, 100),
        duration: Math.max(0, Math.floor(Number(item.duration) || 0)),
        coverUrl: String(item.coverUrl || '').trim(),
        streamType: item.streamType === 'video' ? 'video' : 'audio',
      });
    }
    return items;
  }

  const orderedPersonal: Track[] = [];
  const seenIds = new Set<string>();

  if (params.queue.length > 0) {
    for (const track of params.queue) {
      if (!track || track.id === 'idle' || seenIds.has(track.id)) continue;
      seenIds.add(track.id);
      orderedPersonal.push(track);
    }
    // If currentTrack is playing and not yet inside queue, put it first
    if (
      params.currentTrack &&
      params.currentTrack.id !== 'idle' &&
      !seenIds.has(params.currentTrack.id)
    ) {
      orderedPersonal.unshift(params.currentTrack);
    }
  } else if (params.currentTrack && params.currentTrack.id !== 'idle') {
    orderedPersonal.push(params.currentTrack);
  }

  for (const track of orderedPersonal.slice(0, limit)) {
    const vid = extractYouTubeId(track.vidid || track.id) || String(track.vidid || track.id).trim();
    items.push({
      id: track.id,
      vidid: vid,
      title: String(track.title || 'Untitled Track').trim().slice(0, 140),
      artist: String(track.artist || 'Unknown Artist').trim().slice(0, 100),
      duration: Math.max(0, Math.floor(Number(track.duration) || 0)),
      coverUrl: String(track.coverUrl || '').trim(),
      streamType: 'audio',
    });
  }

  return items;
}

/**
 * Compact stateless token for up to 4 YouTube IDs (always <= 50 chars, valid
 * for Telegram ?start= / ?startapp= 64-char limit if server storage is unavailable).
 */
export function encodeCompactQueueToken(tracks: ShareableQueueTrack[]): string {
  const ytIds = tracks
    .map((t) => extractYouTubeId(t.vidid || t.id))
    .filter((id): id is string => Boolean(id))
    .slice(0, 4);
  if (ytIds.length === 0) return '';
  return `q_${ytIds.join('-')}`;
}

export function decodeCompactQueueToken(token: string): string[] {
  const trimmed = String(token || '').trim();
  if (!trimmed.startsWith('q_')) return [];
  const body = trimmed.slice(2);
  if (!body) return [];
  // Split into 11-char chunks separated by '-' (handle YT IDs that themselves contain '-')
  const results: string[] = [];
  let cursor = 0;
  while (cursor + 11 <= body.length && results.length < 4) {
    const candidate = body.slice(cursor, cursor + 11);
    if (!YT_ID_RE.test(candidate)) break;
    results.push(candidate);
    cursor += 11;
    if (cursor < body.length) {
      if (body[cursor] !== '-') break;
      cursor += 1;
    }
  }
  return results;
}

export function buildTelegramQueueDeepLinks(params: {
  shareId: string;
  tracks: ShareableQueueTrack[];
  botUsername?: string | null;
  origin?: string;
  queueTitle?: string;
}): QueueDeepLinkBundle {
  const cleanShareId = String(params.shareId || '').trim();
  const cleanBot = normalizeBotUsername(params.botUsername);
  const compactToken = encodeCompactQueueToken(params.tracks);
  const startParam = SHARE_ID_RE.test(cleanShareId)
    ? `sq_${cleanShareId}`
    : compactToken || 'sq_queue';

  const safeOrigin = String(params.origin || '').replace(/\/+$/, '');
  const webDeepLink = SHARE_ID_RE.test(cleanShareId)
    ? `${safeOrigin}/?sharedQueue=${encodeURIComponent(cleanShareId)}`
    : `${safeOrigin}/?tgWebAppStartParam=${encodeURIComponent(startParam)}`;

  const botDeepLink = cleanBot
    ? `https://t.me/${cleanBot}?start=${encodeURIComponent(startParam)}`
    : null;
  const miniAppDeepLink = cleanBot
    ? `https://t.me/${cleanBot}?startapp=${encodeURIComponent(startParam)}`
    : null;

  const primaryLink = botDeepLink || webDeepLink;
  const count = params.tracks.length;
  const leadTitle = params.tracks[0]?.title || params.queueTitle || 'Ondine Queue';
  const inviteText =
    count > 1
      ? `Listen to my ${count}-track queue starting with "${leadTitle}" on Ondine`
      : `Listen to "${leadTitle}" on Ondine`;

  const telegramShareUrl = `https://t.me/share/url?url=${encodeURIComponent(primaryLink)}&text=${encodeURIComponent(inviteText)}`;

  return {
    primaryLink,
    botDeepLink,
    miniAppDeepLink,
    webDeepLink,
    telegramShareUrl,
    inviteText,
    botUsername: cleanBot,
    startParam,
  };
}

export interface ParsedSharedQueueRef {
  shareId: string | null;
  compactVidids: string[];
}

export function parseSharedQueueParam(
  startParam?: string | null,
  search?: string | null
): ParsedSharedQueueRef {
  const candidates: string[] = [];

  if (search) {
    const params = new URLSearchParams(search.startsWith('?') ? search.slice(1) : search);
    const directShare = params.get('sharedQueue')?.trim();
    if (directShare) {
      const normalized = directShare.startsWith('sq_') ? directShare.slice(3) : directShare;
      if (SHARE_ID_RE.test(normalized)) {
        return { shareId: normalized, compactVidids: [] };
      }
    }
    const tgStart = params.get('tgWebAppStartParam')?.trim();
    if (tgStart) candidates.push(tgStart);
  }

  if (startParam && startParam.trim()) {
    candidates.push(startParam.trim());
  }

  for (const raw of candidates) {
    if (raw.startsWith('sq_')) {
      const id = raw.slice(3);
      if (SHARE_ID_RE.test(id)) {
        return { shareId: id, compactVidids: [] };
      }
    }
    if (raw.startsWith('q_')) {
      const ids = decodeCompactQueueToken(raw);
      if (ids.length > 0) {
        return { shareId: null, compactVidids: ids };
      }
    }
  }

  return { shareId: null, compactVidids: [] };
}

export function mapSharedTrackToPlayerTrack(item: ShareableQueueTrack, index: number): Track {
  const vid = extractYouTubeId(item.vidid || item.id) || item.vidid || item.id;
  const coverUrl =
    item.coverUrl ||
    (YT_ID_RE.test(vid) ? `https://i.ytimg.com/vi/${vid}/hqdefault.jpg` : '');
  const streamUrl = `/api/music/stream?vidid=${encodeURIComponent(vid)}&title=${encodeURIComponent(item.title)}`;

  return mapRemoteItemToTrack(
    {
      id: item.id || (YT_ID_RE.test(vid) ? `yt-${vid}` : `shared-${index}-${vid}`),
      vidid: vid,
      title: item.title,
      artist: item.artist || 'Shared Queue',
      duration: item.duration || 180,
      coverUrl,
      sourceMirror: 'Shared Queue',
      streamUrl,
    },
    index
  );
}
