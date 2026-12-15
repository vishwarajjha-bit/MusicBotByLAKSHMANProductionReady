import 'dotenv/config';
import express from 'express';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer as createViteServer } from 'vite';
import { WebSocketServer } from 'ws';
import { fetchSyncedLyrics } from './server/lyricsService';
import {
  getHomeStreamingFeed,
  getRelatedTracks,
  handleAudioStreamRequest,
  prefetchMediaTrack,
  raceSearchMusic,
} from './server/musicRacer';
import {
  isValidMongoUri,
  mongoPlaylistBridge,
} from './server/mongoPlaylists';
import {
  buildPlaylistShareUrls,
  extractSharedPlaylistId,
  normalizeTrackKey,
  playlistStore,
  type PlaylistKind,
} from './server/playlistStore';
import { verifyTelegramInitData } from './server/telegramAuth';
import {
  applyVcControlAndEnqueue,
  drainPendingCommands,
  getGroupVcSession,
  isBridgeSecretValid,
  listActiveVcRooms,
  registerBotSocket,
  subscribeRoomSocket,
  unsubscribeSocket,
  upsertBotVcState,
  verifyGroupAdminAccess,
  type VcCommand,
} from './server/vcStore';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3000);

const VALID_ACTIONS = new Set<VcCommand['action']>([
  'play',
  'play_next',
  'pause',
  'resume',
  'skip',
  'replay',
  'stop',
  'seek',
  'speed',
  'set_fx',
  'set_sleep',
  'loop',
  'repeat',
  'autoplay',
  'shuffle',
  'remove_queue',
  'reorder_queue',
  'jump_queue',
  'enqueue',
  'enqueue_playlist',
]);

function resolvePlaylistOwner(body: { initData?: string; guestId?: string }): {
  ownerId: string | null;
  userName: string;
  verifiedTelegram: boolean;
  error?: string;
} {
  const botToken = process.env.BOT_TOKEN?.trim() || '';
  const initData = String(body.initData || '').trim();
  if (initData && botToken) {
    // Allow 7-day auth_date window for playlist reads/writes while enforcing strict HMAC verification
    const verified = verifyTelegramInitData(initData, botToken, 7 * 86400);
    if (verified.valid && verified.user?.id) {
      return {
        ownerId: `tg_${verified.user.id}`,
        userName: verified.user.first_name || verified.user.username || `User ${verified.user.id}`,
        verifiedTelegram: true,
      };
    }
    return {
      ownerId: null,
      userName: 'Listener',
      verifiedTelegram: false,
      error: verified.reason || 'Telegram session verification failed.',
    };
  }
  if (botToken) {
    return {
      ownerId: null,
      userName: 'Listener',
      verifiedTelegram: false,
      error: 'Open Ondine inside Telegram to sync your personal cloud playlists across devices.',
    };
  }
  const rawGuest = String(body.guestId || 'preview-listener').trim().replace(/[^A-Za-z0-9_-]/g, '');
  const safeGuest = rawGuest.slice(0, 48) || 'preview-listener';
  return {
    ownerId: `guest_${safeGuest}`,
    userName: 'Ondine Listener',
    verifiedTelegram: false,
  };
}

function getRequestOrigin(req: express.Request): string {
  const proto = String(req.header('x-forwarded-proto') || req.protocol || 'http').split(',')[0].trim();
  const host = String(req.header('x-forwarded-host') || req.get('host') || '').split(',')[0].trim();
  return host ? `${proto}://${host}` : '';
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '1mb' }));
  // Track the latest VC playing track per chatId so /api/bot/vc-state auto-records Group & User Recents once per song
  const lastRecordedVcTrackByChat = new Map<string, string>();

  // Connect to shared MongoDB database (same MONGO_DB_URI as Telegram Bot) when configured
  void mongoPlaylistBridge.init(playlistStore);

  app.get('/api/health', (_req, res) => {
    res.json({
      ok: true,
      service: 'ondine-miniapp',
      botTokenConfigured: Boolean(process.env.BOT_TOKEN?.trim()),
      musicApiConfigured: Boolean(process.env.API_URL?.trim()),
      musicKeyConfigured: Boolean(process.env.API_KEY?.trim()),
      bridgeConfigured: Boolean(process.env.BOT_BRIDGE_SECRET?.trim()),
      mongoConfigured: isValidMongoUri(process.env.MONGO_DB_URI),
      mongoConnected: mongoPlaylistBridge.isConnected(),
      botUsername: process.env.BOT_USERNAME || '',
      miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
    });
  });

  // ── Native Mini App Music Streaming, Home Feed & Multi-Source Racing ──────
  app.get('/api/music/home', async (req, res) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const refresh = req.query.refresh === '1';
    try {
      const result = await getHomeStreamingFeed(refresh);
      res.json(result);
    } catch {
      res.json({ sections: [], cached: false });
    }
  });

  app.get('/api/music/related', async (req, res) => {
    const vidid = String(req.query.vidid || '').trim();
    const title = String(req.query.title || '').trim();
    const excludeVidids = String(req.query.excludeVidids || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const excludeTitles = String(req.query.excludeTitles || '')
      .split('||')
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const tracks = await getRelatedTracks({
        vidid,
        title,
        excludeVidids,
        excludeTitles,
      });
      res.json({ tracks });
    } catch {
      res.json({ tracks: [] });
    }
  });

  app.get('/api/music/search', async (req, res) => {
    const query = String(req.query.q || req.query.query || '').trim();
    if (!query || query.length > 320) {
      res.status(400).json({ error: 'Provide a search query up to 320 characters.' });
      return;
    }
    const result = await raceSearchMusic(query);
    res.json(result);
  });

  app.get('/api/music/stream', handleAudioStreamRequest);

  app.post('/api/music/prefetch', async (req, res) => {
    const body = (req.body || {}) as {
      vidid?: string;
      title?: string;
      dlType?: 'audio' | 'video';
    };
    const vidid = String(body.vidid || '').trim();
    const title = String(body.title || '').trim() || undefined;
    const dlType = body.dlType === 'video' ? 'video' : 'audio';
    if (!vidid || vidid.length > 256) {
      res.status(400).json({ ok: false, error: 'Missing vidid' });
      return;
    }
    const result = await prefetchMediaTrack(vidid, title, dlType);
    res.json({ ok: result.cached, vidid, ...result });
  });

  app.get('/api/music/lyrics', async (req, res) => {
    const title = String(req.query.title || req.query.q || '').trim();
    const artist = String(req.query.artist || '').trim();
    const durationRaw = Number(req.query.duration || 0);
    const duration = Number.isFinite(durationRaw) && durationRaw > 0 ? durationRaw : 0;

    if (!title || title.length > 220 || artist.length > 160) {
      res.status(400).json({ error: 'Provide a valid track title (max 220 chars).' });
      return;
    }

    try {
      const result = await fetchSyncedLyrics({ title, artist, duration });
      res.json(result);
    } catch {
      res.json({ synced: false, lines: [], plainLyrics: null, lyrics: null, source: 'none' });
    }
  });

  // ── Group VC Discovery & Admin-Verified Remote Control ─────────────────────
  app.get('/api/vc/rooms', (_req, res) => {
    res.json({
      rooms: listActiveVcRooms(),
      botTokenConfigured: Boolean(process.env.BOT_TOKEN?.trim()),
    });
  });

  app.post('/api/vc/session', async (req, res) => {
    const { chatId, initData, sandboxAsAdmin } = (req.body || {}) as {
      chatId?: string;
      initData?: string;
      sandboxAsAdmin?: boolean;
    };
    if (!chatId || !/^-?\d{3,22}$/.test(String(chatId))) {
      res.status(400).json({ error: 'Valid numeric group chatId is required.' });
      return;
    }

    let session = getGroupVcSession(String(chatId));
    const botConfigured = Boolean(process.env.BOT_TOKEN?.trim());

    if (botConfigured || session?.source === 'bot') {
      const access = await verifyGroupAdminAccess({
        chatId: String(chatId),
        initData,
      });
      if (!session && (access.authorized || access.canEnqueue)) {
        session = upsertBotVcState({
          chatId: String(chatId),
          groupTitle: 'Group Voice Chat',
          isPlaying: false,
          progress: 0,
          duration: 0,
          speed: 1,
          loop: 0,
          autoplay: true,
          repeatMode: 'off',
          videoMode: false,
          source: 'bot',
          currentTrack: null,
          queue: [],
        });
      }
      res.json({
        session: session ? { ...session, adminIds: [] } : null,
        access,
      });
      return;
    }

    if (!session) {
      res.json({
        session: null,
        access: {
          authorized: false,
          role: 'guest',
          reason: 'No active Group VC session found for this chat yet.',
        },
      });
      return;
    }

    const isSandboxAdmin = Boolean(sandboxAsAdmin);
    res.json({
      session: { ...session, adminIds: [] },
      access: {
        authorized: isSandboxAdmin,
        canEnqueue: true,
        role: isSandboxAdmin ? 'admin' : 'member',
        userName: isSandboxAdmin ? 'Group Admin' : 'Group Member',
        reason: isSandboxAdmin
          ? undefined
          : 'Playback controls are admin-only, but you can search and add songs to the queue.',
      },
    });
  });

  app.post('/api/vc/control', async (req, res) => {
    const { chatId, initData, action, payload, sandboxAsAdmin } = (req.body || {}) as {
      chatId?: string;
      initData?: string;
      action?: VcCommand['action'];
      payload?: Record<string, unknown>;
      sandboxAsAdmin?: boolean;
    };

    if (!chatId || !/^-?\d{3,22}$/.test(String(chatId))) {
      res.status(400).json({ error: 'Valid chatId is required.' });
      return;
    }
    if (!action || !VALID_ACTIONS.has(action)) {
      res.status(400).json({ error: 'Unsupported VC control action.' });
      return;
    }

    const existing = getGroupVcSession(String(chatId));
    const botConfigured = Boolean(process.env.BOT_TOKEN?.trim());
    let issuedBy = 'Admin';
    let resolvedAccess:
      | {
          authorized: boolean;
          canEnqueue: boolean;
          role: 'admin' | 'member' | 'guest';
          userId?: number;
          userName?: string;
          networkFallback?: boolean;
          reason?: string;
        }
      | undefined;

    if (botConfigured || existing?.source === 'bot') {
      const access = await verifyGroupAdminAccess({
        chatId: String(chatId),
        initData,
      });
      resolvedAccess = access;
      const canPerformAction =
        access.authorized ||
        (action === 'enqueue' && Boolean(access.canEnqueue));
      if (!canPerformAction) {
        res.status(403).json({
          error:
            action === 'enqueue_playlist'
              ? 'Only Group Admins can queue full playlists into Voice Chat. Tap Play All or Share to listen natively in Personal Mode.'
              : access.reason || 'Only group admins can control this Voice Chat.',
          access,
        });
        return;
      }
      issuedBy = access.userName || (access.authorized ? `Admin ${access.userId}` : `Member ${access.userId}`);
    } else {
      if (!existing || existing.source !== 'sandbox') {
        res.status(403).json({
          error: 'BOT_TOKEN must be configured to control live Telegram groups.',
        });
        return;
      }
      if (!sandboxAsAdmin && action !== 'enqueue') {
        res.status(403).json({
          error:
            action === 'enqueue_playlist'
              ? 'Only Group Admins can queue full playlists into Voice Chat. Tap Play All or Share to listen natively in Personal Mode.'
              : 'Only group admins can control this Voice Chat.',
        });
        return;
      }
      issuedBy = sandboxAsAdmin ? 'Preview Group Admin' : 'Preview Group Member';
      resolvedAccess = {
        authorized: Boolean(sandboxAsAdmin),
        canEnqueue: true,
        role: sandboxAsAdmin ? 'admin' : 'member',
        userName: issuedBy,
      };
    }

    const result = applyVcControlAndEnqueue({
      chatId: String(chatId),
      action,
      payload,
      issuedBy,
      issuedByUserId: resolvedAccess?.userId,
    });

    // Keep server-side User Recents (10), Per-Group User Recents (10) & Group Recents (15) up to date when tracks are queued from Mini App
    const groupTitle = result.session.groupTitle || existing?.groupTitle || `Group ${chatId}`;
    const recentOwnerKey = resolvedAccess?.userId ? `tg_${resolvedAccess.userId}` : null;
    if ((action === 'play' || action === 'enqueue' || action === 'play_next') && payload?.track) {
      playlistStore.recordGroupRecent(String(chatId), groupTitle, payload.track);
      if (recentOwnerKey) {
        playlistStore.recordUserRecent(recentOwnerKey, payload.track);
        playlistStore.recordGroupUserRecent(String(chatId), recentOwnerKey, groupTitle, payload.track);
      }
    } else if (action === 'enqueue_playlist' && Array.isArray(payload?.tracks)) {
      for (const item of payload.tracks.slice(0, 15)) {
        playlistStore.recordGroupRecent(String(chatId), groupTitle, item);
        if (recentOwnerKey) {
          playlistStore.recordUserRecent(recentOwnerKey, item);
          playlistStore.recordGroupUserRecent(String(chatId), recentOwnerKey, groupTitle, item);
        }
      }
    }

    res.json({
      ok: true,
      session: { ...result.session, adminIds: [] },
      access: resolvedAccess,
      commandId: result.command.id,
    });
  });

  // Preview Sandbox Seeder (disabled automatically once BOT_TOKEN is configured; no fake demo tracks)
  app.post('/api/vc/sandbox', (req, res) => {
    if (process.env.BOT_TOKEN?.trim()) {
      res.status(403).json({ error: 'Sandbox disabled when BOT_TOKEN is active.' });
      return;
    }
    const body = (req.body || {}) as {
      chatId?: string;
      groupTitle?: string;
    };
    const chatId = body.chatId && /^-?\d+$/.test(body.chatId) ? body.chatId : '-1002489104211';
    const session = upsertBotVcState({
      chatId,
      groupTitle: body.groupTitle || 'Live Group Voice Chat',
      isPlaying: false,
      progress: 0,
      duration: 0,
      speed: 1,
      loop: 0,
      autoplay: true,
      repeatMode: 'off',
      videoMode: false,
      source: 'sandbox',
      currentTrack: null,
      queue: [],
    });
    res.json({ ok: true, session: { ...session, adminIds: [] } });
  });

  // ── Python LakshmanMusic Bot <-> Mini App Bridge Endpoints ─────────────────
  app.post('/api/bot/vc-state', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const body = req.body || {};
    if (!body.chatId) {
      res.status(400).json({ error: 'chatId required' });
      return;
    }
    const session = upsertBotVcState({
      ...body,
      chatId: String(body.chatId),
      source: 'bot',
    });

    // Auto-record live playing VC track into Group Recents (15) & requester's personal Recents (10)
    const liveTrack = body.currentTrack as
      | {
          id?: string;
          vidid?: string;
          title?: string;
          artist?: string;
          duration?: number;
          coverUrl?: string;
          streamType?: 'audio' | 'video';
          requestedByUserId?: number | string | null;
        }
      | null
      | undefined;
    if (liveTrack && liveTrack.title) {
      const chatKey = session.chatId;
      const trackKey = normalizeTrackKey(
        String(liveTrack.vidid || liveTrack.id || ''),
        String(liveTrack.title || '')
      );
      if (trackKey && lastRecordedVcTrackByChat.get(chatKey) !== trackKey) {
        lastRecordedVcTrackByChat.set(chatKey, trackKey);
        playlistStore.recordGroupRecent(chatKey, session.groupTitle, liveTrack);
        const reqUid = String(liveTrack.requestedByUserId || '').trim();
        if (/^\d{3,20}$/.test(reqUid)) {
          const ownerKey = `tg_${reqUid}`;
          playlistStore.recordUserRecent(ownerKey, liveTrack);
          playlistStore.recordGroupUserRecent(chatKey, ownerKey, session.groupTitle, liveTrack);
        }
      }
    }

    res.json({ ok: true, chatId: session.chatId });
  });

  app.get('/api/bot/commands', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    res.json({ commands: drainPendingCommands() });
  });

  // ── Cloud Playlists (User Recents 10, Per-Group User Recents 10, Group Recents 15, Custom & Share Links) ─
  app.post('/api/playlists/me', async (req, res) => {
    const body = (req.body || {}) as { initData?: string; guestId?: string; chatId?: string };
    const resolved = resolvePlaylistOwner(body);
    const chatId = body.chatId && /^-?\d{3,22}$/.test(String(body.chatId)) ? String(body.chatId) : null;
    await mongoPlaylistBridge.refreshOwnerContext(playlistStore, resolved.ownerId, chatId);
    const groupRecents = chatId ? playlistStore.getGroupRecents(chatId) : null;

    if (!resolved.ownerId) {
      res.json({
        ok: false,
        requiresTelegram: true,
        error: resolved.error,
        botUsername: process.env.BOT_USERNAME || '',
        miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
        userRecents: [],
        savedTracks: [],
        groupRecents,
        groupUserRecents: null,
        allGroupRecents: groupRecents ? [groupRecents] : [],
        allGroupUserRecents: [],
        customPlaylists: [],
      });
      return;
    }

    if (chatId) {
      playlistStore.linkUserToGroup(resolved.ownerId, chatId);
    }

    res.json({
      ok: true,
      ownerId: resolved.ownerId,
      userName: resolved.userName,
      verifiedTelegram: resolved.verifiedTelegram,
      botUsername: process.env.BOT_USERNAME || '',
      miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
      userRecents: playlistStore.getUserRecents(resolved.ownerId),
      savedTracks: playlistStore.getUserSavedTracks(resolved.ownerId),
      groupRecents,
      groupUserRecents: chatId ? playlistStore.getGroupUserRecents(chatId, resolved.ownerId) : null,
      allGroupRecents: playlistStore.getUserKnownGroupRecents(resolved.ownerId, chatId),
      allGroupUserRecents: playlistStore.getAllUserGroupPersonalRecents(resolved.ownerId),
      customPlaylists: playlistStore.listCustomPlaylists(resolved.ownerId),
    });
  });

  app.post('/api/playlists/custom', (req, res) => {
    const body = (req.body || {}) as {
      initData?: string;
      guestId?: string;
      name?: string;
      description?: string;
    };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const result = playlistStore.createCustomPlaylist(resolved.ownerId, body.name || '', body.description);
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    res.json({
      ok: true,
      playlist: result.playlist,
      customPlaylists: playlistStore.listCustomPlaylists(resolved.ownerId),
    });
  });

  app.post('/api/playlists/custom/:id/tracks', (req, res) => {
    const body = (req.body || {}) as { initData?: string; guestId?: string; track?: unknown };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const result = playlistStore.addTrackToCustomPlaylist(resolved.ownerId, String(req.params.id), body.track);
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    res.json({
      ok: true,
      playlist: result.playlist,
      customPlaylists: playlistStore.listCustomPlaylists(resolved.ownerId),
    });
  });

  app.delete('/api/playlists/custom/:id/tracks/:trackId', (req, res) => {
    const body = (req.body || {}) as { initData?: string; guestId?: string };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const result = playlistStore.removeTrackFromCustomPlaylist(
      resolved.ownerId,
      String(req.params.id),
      String(req.params.trackId)
    );
    if (!result.ok) {
      res.status(404).json(result);
      return;
    }
    res.json({
      ok: true,
      playlist: result.playlist,
      customPlaylists: playlistStore.listCustomPlaylists(resolved.ownerId),
    });
  });

  app.delete('/api/playlists/custom/:id', (req, res) => {
    const body = (req.body || {}) as { initData?: string; guestId?: string };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const deleted = playlistStore.deleteCustomPlaylist(resolved.ownerId, String(req.params.id));
    if (!deleted) {
      res.status(404).json({ ok: false, error: 'Playlist not found.' });
      return;
    }
    res.json({
      ok: true,
      customPlaylists: playlistStore.listCustomPlaylists(resolved.ownerId),
    });
  });

  app.post('/api/playlists/recent', (req, res) => {
    const body = (req.body || {}) as { initData?: string; guestId?: string; track?: unknown };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const userRecents = playlistStore.recordUserRecent(resolved.ownerId, body.track);
    res.json({ ok: true, userRecents });
  });

  app.post('/api/playlists/saved/toggle', (req, res) => {
    const body = (req.body || {}) as {
      initData?: string;
      guestId?: string;
      track?: unknown;
      trackId?: string;
    };
    const resolved = resolvePlaylistOwner(body);
    if (!resolved.ownerId) {
      res.status(401).json({ ok: false, error: resolved.error || 'Authentication required.' });
      return;
    }
    const result = playlistStore.toggleUserSavedTrack(
      resolved.ownerId,
      body.track,
      typeof body.trackId === 'string' ? body.trackId : undefined
    );
    res.json({ ok: true, saved: result.saved, savedTracks: result.tracks });
  });

  app.post('/api/playlists/share', (req, res) => {
    const body = (req.body || {}) as {
      initData?: string;
      guestId?: string;
      kind?: PlaylistKind;
      playlistId?: string;
      chatId?: string;
      name?: string;
      tracks?: unknown[];
    };
    const resolved = resolvePlaylistOwner(body);
    const kind: PlaylistKind =
      body.kind === 'user_recents' ||
      body.kind === 'group_recents' ||
      body.kind === 'group_user_recents'
        ? body.kind
        : 'custom';

    let tracks: unknown[] = Array.isArray(body.tracks) ? body.tracks : [];
    let name = String(body.name || '').trim();
    let sourcePlaylistId: string | undefined;
    let sourceChatId: string | undefined;

    if (kind === 'user_recents') {
      if (resolved.ownerId) {
        const stored = playlistStore.getUserRecents(resolved.ownerId);
        if (stored.length > 0) tracks = stored;
      }
      name = name || `${resolved.userName}'s Recents`;
    } else if (kind === 'group_user_recents') {
      const chatId = body.chatId && /^-?\d{3,22}$/.test(String(body.chatId)) ? String(body.chatId) : '';
      sourceChatId = chatId || undefined;
      if (resolved.ownerId && chatId) {
        const stored = playlistStore.getGroupUserRecents(chatId, resolved.ownerId);
        if (stored && stored.tracks.length > 0) {
          tracks = stored.tracks;
          name = name || `${resolved.userName}'s Requests · ${stored.groupTitle}`;
        }
      }
      name = name || `${resolved.userName}'s Group Requests`;
    } else if (kind === 'group_recents') {
      const chatId = body.chatId && /^-?\d{3,22}$/.test(String(body.chatId)) ? String(body.chatId) : '';
      sourceChatId = chatId || undefined;
      if (chatId) {
        const stored = playlistStore.getGroupRecents(chatId);
        if (stored && stored.tracks.length > 0) {
          tracks = stored.tracks;
          name = name || `${stored.groupTitle} · Group Recents`;
        }
      }
      name = name || 'Group Recents';
    } else {
      sourcePlaylistId = body.playlistId ? String(body.playlistId).trim() : undefined;
      if (resolved.ownerId && sourcePlaylistId) {
        const found = playlistStore
          .listCustomPlaylists(resolved.ownerId)
          .find((p) => p.id === sourcePlaylistId);
        if (found) {
          if (found.tracks.length > 0) tracks = found.tracks;
          name = name || found.name;
        }
      }
      name = name || 'Custom Playlist';
    }

    const shared = playlistStore.createSharedPlaylist({
      kind,
      name,
      ownerName: resolved.userName,
      ownerId: resolved.ownerId || undefined,
      sourcePlaylistId,
      sourceChatId,
      tracks,
    });

    if (!shared) {
      res.status(400).json({ ok: false, error: 'Add at least 1 song before sharing this playlist.' });
      return;
    }

    const urls = buildPlaylistShareUrls({
      shareId: shared.id,
      botUsername: process.env.BOT_USERNAME || '',
      miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
      origin: getRequestOrigin(req),
    });

    res.json({
      ok: true,
      shared,
      ...urls,
    });
  });

  app.get('/api/playlists/shared/:shareId', async (req, res) => {
    const id = extractSharedPlaylistId(String(req.params.shareId || '')) || String(req.params.shareId || '');
    let shared = playlistStore.getSharedPlaylist(id);
    if (!shared) {
      await mongoPlaylistBridge.refreshSharedPlaylist(playlistStore, id);
      shared = playlistStore.getSharedPlaylist(id);
    }
    if (!shared) {
      res.status(404).json({ ok: false, error: 'Shared playlist not found or expired.' });
      return;
    }
    const urls = buildPlaylistShareUrls({
      shareId: shared.id,
      botUsername: process.env.BOT_USERNAME || '',
      miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
      origin: getRequestOrigin(req),
    });
    res.json({ ok: true, shared, ...urls });
  });

  // Bot-side playlist bridge endpoints (guarded by BOT_BRIDGE_SECRET when configured)
  app.post('/api/bot/playlists/record', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const body = (req.body || {}) as {
      userId?: number | string;
      chatId?: number | string;
      groupTitle?: string;
      track?: unknown;
    };
    const hasValidUser = Boolean(body.userId && /^\d{3,20}$/.test(String(body.userId)));
    const hasValidChat = Boolean(body.chatId && /^-?\d{3,22}$/.test(String(body.chatId)));
    const userRecents = hasValidUser
      ? playlistStore.recordUserRecent(`tg_${body.userId}`, body.track)
      : null;
    const groupRecents = hasValidChat
      ? playlistStore.recordGroupRecent(String(body.chatId), body.groupTitle, body.track)
      : null;
    const groupUserRecents =
      hasValidUser && hasValidChat
        ? playlistStore.recordGroupUserRecent(
            String(body.chatId),
            `tg_${body.userId}`,
            body.groupTitle,
            body.track
          )
        : null;
    res.json({
      ok: true,
      userRecentsCount: userRecents?.length ?? 0,
      groupRecentsCount: groupRecents?.tracks.length ?? 0,
      groupUserRecentsCount: groupUserRecents?.tracks.length ?? 0,
    });
  });

  app.post('/api/bot/playlists/saved/toggle', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const body = (req.body || {}) as {
      userId?: number | string;
      track?: unknown;
      mode?: 'toggle' | 'add' | 'remove';
    };
    const uid = String(body.userId || '').trim();
    if (!/^\d{3,20}$/.test(uid)) {
      res.status(400).json({ ok: false, error: 'Invalid userId' });
      return;
    }
    const mode = body.mode === 'add' || body.mode === 'remove' ? body.mode : 'toggle';
    const result = playlistStore.toggleUserSavedTrack(`tg_${uid}`, body.track, undefined, Date.now(), mode);
    res.json({
      ok: true,
      saved: result.saved,
      savedCount: result.tracks.length,
    });
  });

  app.get('/api/bot/playlists/user/:userId', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const uid = String(req.params.userId || '').trim();
    if (!/^\d{3,20}$/.test(uid)) {
      res.status(400).json({ ok: false, error: 'Invalid userId' });
      return;
    }
    const ownerKey = `tg_${uid}`;
    res.json({
      ok: true,
      userRecents: playlistStore.getUserRecents(ownerKey),
      customPlaylists: playlistStore.listCustomPlaylists(ownerKey),
    });
  });

  app.get('/api/bot/playlists/group/:chatId', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const cid = String(req.params.chatId || '').trim();
    if (!/^-?\d{3,22}$/.test(cid)) {
      res.status(400).json({ ok: false, error: 'Invalid chatId' });
      return;
    }
    res.json({
      ok: true,
      groupRecents: playlistStore.getGroupRecents(cid),
    });
  });

  app.post('/api/bot/playlists/custom', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const body = (req.body || {}) as {
      userId?: number | string;
      op?: 'create' | 'add' | 'delete';
      name?: string;
      playlistId?: string;
      track?: unknown;
    };
    const uid = String(body.userId || '').trim();
    if (!/^\d{3,20}$/.test(uid)) {
      res.status(400).json({ ok: false, error: 'Invalid userId' });
      return;
    }
    const ownerKey = `tg_${uid}`;
    if (body.op === 'create') {
      const result = playlistStore.createCustomPlaylist(ownerKey, body.name || '');
      res.status(result.ok ? 200 : 400).json(result);
      return;
    }
    if (body.op === 'add' && body.playlistId) {
      const result = playlistStore.addTrackToCustomPlaylist(ownerKey, body.playlistId, body.track);
      res.status(result.ok ? 200 : 400).json(result);
      return;
    }
    if (body.op === 'delete' && body.playlistId) {
      const ok = playlistStore.deleteCustomPlaylist(ownerKey, body.playlistId);
      res.status(ok ? 200 : 404).json({ ok });
      return;
    }
    res.status(400).json({ ok: false, error: 'Unsupported playlist operation' });
  });

  app.post('/api/bot/playlists/share', (req, res) => {
    if (process.env.BOT_BRIDGE_SECRET && !isBridgeSecretValid(req.header('x-bot-secret'))) {
      res.status(401).json({ error: 'Invalid x-bot-secret' });
      return;
    }
    const body = (req.body || {}) as {
      kind?: PlaylistKind;
      name?: string;
      ownerName?: string;
      userId?: number | string;
      playlistId?: string;
      chatId?: number | string;
      tracks?: unknown[];
      botUsername?: string;
    };
    const ownerId = body.userId ? `tg_${body.userId}` : undefined;
    const kind: PlaylistKind =
      body.kind === 'user_recents' || body.kind === 'group_recents' ? body.kind : 'custom';

    let tracks = Array.isArray(body.tracks) ? body.tracks : [];
    if (tracks.length === 0) {
      if (kind === 'user_recents' && ownerId) {
        tracks = playlistStore.getUserRecents(ownerId);
      } else if (kind === 'group_recents' && body.chatId) {
        tracks = playlistStore.getGroupRecents(String(body.chatId))?.tracks || [];
      } else if (kind === 'custom' && ownerId && body.playlistId) {
        tracks =
          playlistStore.listCustomPlaylists(ownerId).find((p) => p.id === body.playlistId)?.tracks || [];
      }
    }

    const shared = playlistStore.createSharedPlaylist({
      kind,
      name: body.name || 'Shared Playlist',
      ownerName: body.ownerName || 'Ondine Listener',
      ownerId,
      sourcePlaylistId: body.playlistId,
      sourceChatId: body.chatId ? String(body.chatId) : undefined,
      tracks,
    });
    if (!shared) {
      res.status(400).json({ ok: false, error: 'Playlist has no tracks to share.' });
      return;
    }
    const urls = buildPlaylistShareUrls({
      shareId: shared.id,
      botUsername: body.botUsername || process.env.BOT_USERNAME || '',
      miniAppShortName: process.env.MINI_APP_SHORT_NAME || '',
      origin: getRequestOrigin(req),
    });
    res.json({ ok: true, shared, ...urls });
  });

  // ── HTTP + WebSocket Server + Vite Middleware ──────────────────────────────
  const server = http.createServer(app);
  const wss = new WebSocketServer({ server, path: '/ws' });

  wss.on('connection', (ws) => {
    ws.on('message', (raw) => {
      try {
        const msg = JSON.parse(raw.toString()) as {
          type?: string;
          chatId?: string;
          secret?: string;
        };
        if (msg.type === 'subscribe' && msg.chatId) {
          subscribeRoomSocket(String(msg.chatId), ws);
          const session = getGroupVcSession(String(msg.chatId));
          if (session) {
            ws.send(
              JSON.stringify({
                event: 'vc:state',
                chatId: String(msg.chatId),
                session: { ...session, adminIds: [] },
              })
            );
          }
        } else if (msg.type === 'bot_auth') {
          if (!process.env.BOT_BRIDGE_SECRET || isBridgeSecretValid(msg.secret)) {
            registerBotSocket(ws);
            ws.send(JSON.stringify({ event: 'bot:authenticated', ok: true }));
          } else {
            ws.close(1008, 'Unauthorized bot secret');
          }
        }
      } catch {
        // Ignore malformed socket frames
      }
    });

    ws.on('close', () => {
      unsubscribeSocket(ws);
    });
  });

  const isProd = process.env.NODE_ENV === 'production';
  if (!isProd) {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      const indexHtml = path.resolve(distDir, 'index.html');
      if (fs.existsSync(indexHtml)) {
        res.sendFile(indexHtml);
      } else {
        res.status(404).send('Build output missing. Run npm run build.');
      }
    });
  }

  server.listen(PORT, '0.0.0.0', () => {
    console.log(`Ondine Mini App & Bot Bridge running on http://0.0.0.0:${PORT}`);
  });

  const handleShutdown = () => {
    void mongoPlaylistBridge.close().finally(() => {
      server.close(() => process.exit(0));
    });
  };
  process.once('SIGTERM', handleShutdown);
  process.once('SIGINT', handleShutdown);
}

startServer().catch((err) => {
  console.error('Failed to start Ondine server:', err);
  process.exit(1);
});
