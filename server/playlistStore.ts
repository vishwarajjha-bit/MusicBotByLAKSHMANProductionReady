import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export const USER_RECENTS_LIMIT = 10;
export const GROUP_RECENTS_LIMIT = 15;
export const MAX_SAVED_TRACKS_PER_USER = 200;
export const MAX_CUSTOM_PLAYLISTS_PER_USER = 25;
export const MAX_TRACKS_PER_CUSTOM_PLAYLIST = 50;
export const MAX_SHARED_PLAYLISTS = 2000;

export type PlaylistKind = 'custom' | 'user_recents' | 'group_recents' | 'group_user_recents';

export interface StoredPlaylistTrack {
  id: string;
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  streamType: 'audio' | 'video';
  addedAt: number;
}

export interface StoredCustomPlaylist {
  id: string;
  ownerId: string;
  name: string;
  description: string;
  tracks: StoredPlaylistTrack[];
  createdAt: string;
  updatedAt: number;
}

export interface StoredGroupRecents {
  chatId: string;
  groupTitle: string;
  tracks: StoredPlaylistTrack[];
  updatedAt: number;
}

export interface StoredGroupUserRecents {
  chatId: string;
  groupTitle: string;
  ownerId: string;
  tracks: StoredPlaylistTrack[];
  updatedAt: number;
}

export interface StoredSharedPlaylist {
  id: string;
  token: string;
  kind: PlaylistKind;
  name: string;
  ownerName: string;
  ownerId?: string;
  sourcePlaylistId?: string;
  sourceChatId?: string;
  tracks: StoredPlaylistTrack[];
  createdAt: number;
}

interface PersistedPlaylistDatabase {
  version: 1;
  userRecents: Record<string, StoredPlaylistTrack[]>;
  userSavedTracks: Record<string, StoredPlaylistTrack[]>;
  groupRecents: Record<string, StoredGroupRecents>;
  groupUserRecents: Record<string, Record<string, StoredGroupUserRecents>>;
  userKnownGroups: Record<string, string[]>;
  customPlaylists: Record<string, StoredCustomPlaylist[]>;
  sharedPlaylists: Record<string, StoredSharedPlaylist>;
}

export type PlaylistMutationEvent =
  | { type: 'user_recents'; ownerId: string; tracks: StoredPlaylistTrack[] }
  | { type: 'user_saved_tracks'; ownerId: string; tracks: StoredPlaylistTrack[] }
  | { type: 'group_recents'; group: StoredGroupRecents }
  | { type: 'group_user_recents'; entry: StoredGroupUserRecents }
  | { type: 'user_known_groups'; ownerId: string; groups: string[] }
  | { type: 'custom_playlists'; ownerId: string; playlists: StoredCustomPlaylist[] }
  | { type: 'shared_playlist'; shared: StoredSharedPlaylist };

export type PlaylistMutationListener = (event: PlaylistMutationEvent) => void;

const DEFAULT_STORE_PATH = path.resolve(process.cwd(), '.ondine-data', 'playlists.json');

export function normalizeTrackKey(vidid: string, title: string): string {
  const cleanVid = String(vidid || '').trim().replace(/^yt-/, '');
  if (/^[A-Za-z0-9_-]{8,20}$/.test(cleanVid)) {
    return `vid:${cleanVid}`;
  }
  const cleanTitle = String(title || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
  return `title:${cleanTitle.slice(0, 80)}`;
}

export function sanitizePlaylistTrack(raw: unknown, now = Date.now()): StoredPlaylistTrack | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  const rawVid = String(obj.vidid || obj.id || '').trim().slice(0, 80);
  const title = String(obj.title || '').trim().slice(0, 160);
  if (!title) return null;

  const cleanVid = rawVid.startsWith('yt-') ? rawVid.slice(3) : rawVid;
  const fallbackId = cleanVid || crypto.createHash('sha1').update(title.toLowerCase()).digest('hex').slice(0, 12);
  const id = String(obj.id || `yt-${fallbackId}`).trim().slice(0, 96);
  const artist = String(obj.artist || 'Requested Track').trim().slice(0, 120) || 'Requested Track';
  const durNum = Number(obj.duration);
  const duration = Number.isFinite(durNum) && durNum > 0 ? Math.min(43200, Math.floor(durNum)) : 0;
  const coverRaw = String(obj.coverUrl || '').trim().slice(0, 500);
  const coverUrl = /^https?:\/\//i.test(coverRaw)
    ? coverRaw
    : /^[A-Za-z0-9_-]{11}$/.test(cleanVid)
      ? `https://i.ytimg.com/vi/${cleanVid}/hqdefault.jpg`
      : '';
  const streamType = obj.streamType === 'video' ? 'video' : 'audio';
  const addedNum = Number(obj.addedAt);
  const addedAt = Number.isFinite(addedNum) && addedNum > 0 ? Math.floor(addedNum) : now;

  return {
    id,
    vidid: cleanVid || fallbackId,
    title,
    artist,
    duration,
    coverUrl,
    streamType,
    addedAt,
  };
}

/**
 * Insert a track at the head of a bounded recents list (deduplicated by vidid/title).
 * When the list exceeds `limit`, the oldest track(s) at the tail are evicted one by one.
 */
export function pushTrackWithLimit(
  existing: StoredPlaylistTrack[],
  incoming: StoredPlaylistTrack,
  limit: number
): StoredPlaylistTrack[] {
  const safeLimit = Math.max(1, Math.floor(limit));
  const incomingKey = normalizeTrackKey(incoming.vidid, incoming.title);
  const deduped = existing.filter(
    (item) => normalizeTrackKey(item.vidid, item.title) !== incomingKey
  );
  return [incoming, ...deduped].slice(0, safeLimit);
}

export function extractSharedPlaylistId(rawInput: string): string | null {
  const text = String(rawInput || '').trim();
  if (!text) return null;

  // Direct token: pl_abc1234567
  const bare = /^pl_([A-Za-z0-9_-]{6,24})$/.exec(text);
  if (bare) return bare[1];

  // Query param or start/startapp parameter inside any URL
  const paramMatch = /(?:[?&](?:start|startapp|pl)=)(?:pl_)?([A-Za-z0-9_-]{6,24})(?:[&#\s]|$)/i.exec(
    text
  );
  if (paramMatch) return paramMatch[1];

  // Path style: /pl/<id>
  const pathMatch = /\/pl\/(?:pl_)?([A-Za-z0-9_-]{6,24})(?:[/?#\s]|$)/i.exec(text);
  if (pathMatch) return pathMatch[1];

  return null;
}

export function buildPlaylistShareUrls(input: {
  shareId: string;
  botUsername?: string;
  miniAppShortName?: string;
  origin?: string;
}): {
  token: string;
  telegramLink: string;
  miniAppLink: string;
  playCommand: string;
} {
  const cleanId = String(input.shareId || '').trim().replace(/^pl_/, '');
  const token = `pl_${cleanId}`;
  const bot = String(input.botUsername || '').trim().replace(/^@/, '');
  const shortName = String(input.miniAppShortName || '').trim().replace(/^\/+|\/+$/g, '');
  const origin = String(input.origin || '').trim().replace(/\/+$/, '');

  const telegramLink = bot
    ? `https://t.me/${bot}?start=${token}`
    : origin
      ? `${origin}/?pl=${token}`
      : `https://t.me/ondine?start=${token}`;

  const miniAppLink = bot
    ? shortName
      ? `https://t.me/${bot}/${shortName}?startapp=${token}`
      : `https://t.me/${bot}?startapp=${token}`
    : origin
      ? `${origin}/?pl=${token}`
      : telegramLink;

  return {
    token,
    telegramLink,
    miniAppLink,
    playCommand: `/play ${telegramLink}`,
  };
}

export class PlaylistStore {
  private readonly filePath: string;
  private data: PersistedPlaylistDatabase;
  private listeners: Set<PlaylistMutationListener> = new Set();

  constructor(filePath?: string) {
    this.filePath = filePath || process.env.PLAYLIST_STORE_PATH || DEFAULT_STORE_PATH;
    this.data = this.loadFromDisk();
  }

  onMutation(listener: PlaylistMutationListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emitMutation(event: PlaylistMutationEvent): void {
    for (const listener of this.listeners) {
      try {
        listener(event);
      } catch {
        // External persistence errors never break in-memory operations
      }
    }
  }

  /**
   * Hydrate / merge external database snapshots (e.g., MongoDB) into in-memory state
   * without triggering write-through loops.
   */
  hydrateFromExternal(snapshot: {
    userRecents?: Record<string, StoredPlaylistTrack[]>;
    userSavedTracks?: Record<string, StoredPlaylistTrack[]>;
    groupRecents?: Record<string, StoredGroupRecents>;
    groupUserRecents?: Record<string, Record<string, StoredGroupUserRecents>>;
    userKnownGroups?: Record<string, string[]>;
    customPlaylists?: Record<string, StoredCustomPlaylist[]>;
    sharedPlaylists?: Record<string, StoredSharedPlaylist>;
  }): void {
    if (snapshot.userRecents) {
      for (const [ownerKey, tracks] of Object.entries(snapshot.userRecents)) {
        const cleanKey = this.cleanOwnerKey(ownerKey);
        if (!cleanKey || !Array.isArray(tracks)) continue;
        this.data.userRecents[cleanKey] = tracks.slice(0, USER_RECENTS_LIMIT);
      }
    }
    if (snapshot.userSavedTracks) {
      for (const [ownerKey, tracks] of Object.entries(snapshot.userSavedTracks)) {
        const cleanKey = this.cleanOwnerKey(ownerKey);
        if (!cleanKey || !Array.isArray(tracks)) continue;
        this.data.userSavedTracks[cleanKey] = tracks.slice(0, MAX_SAVED_TRACKS_PER_USER);
      }
    }
    if (snapshot.groupRecents) {
      for (const [chatKey, group] of Object.entries(snapshot.groupRecents)) {
        const cleanChat = String(chatKey || '').trim();
        if (!cleanChat || !group) continue;
        this.data.groupRecents[cleanChat] = {
          ...group,
          chatId: cleanChat,
          tracks: (group.tracks || []).slice(0, GROUP_RECENTS_LIMIT),
        };
      }
    }
    if (snapshot.groupUserRecents) {
      for (const [chatKey, byOwner] of Object.entries(snapshot.groupUserRecents)) {
        const cleanChat = String(chatKey || '').trim();
        if (!cleanChat || !byOwner) continue;
        if (!this.data.groupUserRecents[cleanChat]) {
          this.data.groupUserRecents[cleanChat] = {};
        }
        for (const [ownerKey, entry] of Object.entries(byOwner)) {
          const cleanOwner = this.cleanOwnerKey(ownerKey);
          if (!cleanOwner || !entry) continue;
          this.data.groupUserRecents[cleanChat][cleanOwner] = {
            ...entry,
            chatId: cleanChat,
            ownerId: cleanOwner,
            tracks: (entry.tracks || []).slice(0, USER_RECENTS_LIMIT),
          };
          const prevGroups = this.data.userKnownGroups[cleanOwner] || [];
          if (!prevGroups.includes(cleanChat)) {
            this.data.userKnownGroups[cleanOwner] = [cleanChat, ...prevGroups].slice(0, 20);
          }
        }
      }
    }
    if (snapshot.userKnownGroups) {
      for (const [ownerKey, groups] of Object.entries(snapshot.userKnownGroups)) {
        const cleanOwner = this.cleanOwnerKey(ownerKey);
        if (!cleanOwner || !Array.isArray(groups)) continue;
        const merged = Array.from(
          new Set([...groups, ...(this.data.userKnownGroups[cleanOwner] || [])])
        )
          .map((g) => String(g || '').trim())
          .filter(Boolean)
          .slice(0, 20);
        this.data.userKnownGroups[cleanOwner] = merged;
      }
    }
    if (snapshot.customPlaylists) {
      for (const [ownerKey, list] of Object.entries(snapshot.customPlaylists)) {
        const cleanOwner = this.cleanOwnerKey(ownerKey);
        if (!cleanOwner || !Array.isArray(list)) continue;
        this.data.customPlaylists[cleanOwner] = list.slice(0, MAX_CUSTOM_PLAYLISTS_PER_USER);
      }
    }
    if (snapshot.sharedPlaylists) {
      for (const [shareId, shared] of Object.entries(snapshot.sharedPlaylists)) {
        const cleanId = String(shareId || '').trim();
        if (!cleanId || !shared) continue;
        this.data.sharedPlaylists[cleanId] = shared;
      }
    }
    this.persist();
  }

  private createEmptyDb(): PersistedPlaylistDatabase {
    return {
      version: 1,
      userRecents: {},
      userSavedTracks: {},
      groupRecents: {},
      groupUserRecents: {},
      userKnownGroups: {},
      customPlaylists: {},
      sharedPlaylists: {},
    };
  }

  private loadFromDisk(): PersistedPlaylistDatabase {
    try {
      if (!fs.existsSync(this.filePath)) {
        return this.createEmptyDb();
      }
      const raw = fs.readFileSync(this.filePath, 'utf8');
      const parsed = JSON.parse(raw) as Partial<PersistedPlaylistDatabase>;
      return {
        version: 1,
        userRecents: parsed.userRecents && typeof parsed.userRecents === 'object' ? parsed.userRecents : {},
        userSavedTracks:
          parsed.userSavedTracks && typeof parsed.userSavedTracks === 'object'
            ? parsed.userSavedTracks
            : {},
        groupRecents: parsed.groupRecents && typeof parsed.groupRecents === 'object' ? parsed.groupRecents : {},
        groupUserRecents:
          parsed.groupUserRecents && typeof parsed.groupUserRecents === 'object'
            ? parsed.groupUserRecents
            : {},
        userKnownGroups:
          parsed.userKnownGroups && typeof parsed.userKnownGroups === 'object'
            ? parsed.userKnownGroups
            : {},
        customPlaylists:
          parsed.customPlaylists && typeof parsed.customPlaylists === 'object' ? parsed.customPlaylists : {},
        sharedPlaylists:
          parsed.sharedPlaylists && typeof parsed.sharedPlaylists === 'object' ? parsed.sharedPlaylists : {},
      };
    } catch {
      return this.createEmptyDb();
    }
  }

  private persist(): void {
    try {
      const dir = path.dirname(this.filePath);
      fs.mkdirSync(dir, { recursive: true });
      const tmp = `${this.filePath}.${process.pid}.tmp`;
      fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2), 'utf8');
      fs.renameSync(tmp, this.filePath);
    } catch {
      // Non-fatal in read-only or ephemeral sandboxes
    }
  }

  private generateShortId(prefix = ''): string {
    const raw = crypto.randomBytes(8).toString('base64url').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 10);
    return prefix ? `${prefix}${raw}` : raw;
  }

  private cleanOwnerKey(ownerId: string | number): string {
    return String(ownerId || '').trim().slice(0, 64);
  }

  // ── User Recents (Max 10 FIFO) ─────────────────────────────────────────────
  getUserRecents(ownerId: string | number): StoredPlaylistTrack[] {
    const key = this.cleanOwnerKey(ownerId);
    if (!key) return [];
    return [...(this.data.userRecents[key] || [])];
  }

  recordUserRecent(ownerId: string | number, rawTrack: unknown, now = Date.now()): StoredPlaylistTrack[] {
    const key = this.cleanOwnerKey(ownerId);
    const track = sanitizePlaylistTrack(rawTrack, now);
    if (!key || !track) return this.getUserRecents(key);

    const next = pushTrackWithLimit(this.data.userRecents[key] || [], track, USER_RECENTS_LIMIT);
    this.data.userRecents[key] = next;
    this.persist();
    this.emitMutation({ type: 'user_recents', ownerId: key, tracks: [...next] });
    return [...next];
  }

  // ── User Saved / Liked Tracks (Cross-Device & Bot ❤️ Save, Max 200) ────────
  getUserSavedTracks(ownerId: string | number): StoredPlaylistTrack[] {
    const key = this.cleanOwnerKey(ownerId);
    if (!key) return [];
    return [...(this.data.userSavedTracks[key] || [])];
  }

  toggleUserSavedTrack(
    ownerId: string | number,
    rawTrack: unknown,
    fallbackTrackId?: string,
    now = Date.now(),
    mode: 'toggle' | 'add' | 'remove' = 'toggle'
  ): { saved: boolean; tracks: StoredPlaylistTrack[] } {
    const key = this.cleanOwnerKey(ownerId);
    if (!key) return { saved: false, tracks: [] };

    const existing = this.data.userSavedTracks[key] || [];
    const track = sanitizePlaylistTrack(rawTrack, now);

    if (!track) {
      const needle = String(fallbackTrackId || '').trim();
      if (!needle) return { saved: false, tracks: [...existing] };
      const cleanNeedle = needle.startsWith('yt-') ? needle.slice(3) : needle;
      const filtered = existing.filter(
        (item) => item.id !== needle && item.vidid !== needle && item.vidid !== cleanNeedle
      );
      if (filtered.length !== existing.length) {
        this.data.userSavedTracks[key] = filtered;
        this.persist();
        this.emitMutation({ type: 'user_saved_tracks', ownerId: key, tracks: [...filtered] });
      }
      return { saved: false, tracks: [...filtered] };
    }

    const incomingKey = normalizeTrackKey(track.vidid, track.title);
    const matchesIncoming = (item: StoredPlaylistTrack) =>
      normalizeTrackKey(item.vidid, item.title) === incomingKey || item.id === track.id;
    const alreadyExists = existing.some(matchesIncoming);

    const shouldRemove = mode === 'remove' || (mode === 'toggle' && alreadyExists);
    let next: StoredPlaylistTrack[];
    let saved: boolean;
    if (shouldRemove) {
      next = existing.filter((item) => !matchesIncoming(item));
      saved = false;
    } else {
      const deduped = existing.filter((item) => !matchesIncoming(item));
      next = [track, ...deduped].slice(0, MAX_SAVED_TRACKS_PER_USER);
      saved = true;
    }

    this.data.userSavedTracks[key] = next;
    this.persist();
    this.emitMutation({ type: 'user_saved_tracks', ownerId: key, tracks: [...next] });
    return { saved, tracks: [...next] };
  }

  // ── Group Recents (Max 15 FIFO) ────────────────────────────────────────────
  getGroupRecents(chatId: string | number): StoredGroupRecents | null {
    const key = String(chatId || '').trim();
    if (!key) return null;
    const entry = this.data.groupRecents[key];
    if (!entry) return null;
    return {
      ...entry,
      tracks: [...entry.tracks],
    };
  }

  recordGroupRecent(
    chatId: string | number,
    groupTitle: string | undefined,
    rawTrack: unknown,
    now = Date.now()
  ): StoredGroupRecents | null {
    const key = String(chatId || '').trim();
    const track = sanitizePlaylistTrack(rawTrack, now);
    if (!key || !track) return this.getGroupRecents(key);

    const prev = this.data.groupRecents[key];
    const cleanTitle = String(groupTitle || prev?.groupTitle || 'Group Recents').trim().slice(0, 80) || 'Group Recents';
    const nextTracks = pushTrackWithLimit(prev?.tracks || [], track, GROUP_RECENTS_LIMIT);
    const updated: StoredGroupRecents = {
      chatId: key,
      groupTitle: cleanTitle,
      tracks: nextTracks,
      updatedAt: now,
    };
    this.data.groupRecents[key] = updated;
    // Keep any existing per-group user titles synced with latest groupTitle
    const perGroupUsers = this.data.groupUserRecents[key];
    if (perGroupUsers) {
      for (const owner of Object.keys(perGroupUsers)) {
        perGroupUsers[owner] = {
          ...perGroupUsers[owner],
          groupTitle: cleanTitle,
        };
      }
    }
    this.persist();
    this.emitMutation({ type: 'group_recents', group: { ...updated, tracks: [...updated.tracks] } });
    return { ...updated, tracks: [...updated.tracks] };
  }

  // ── Per-Group User Recents (Max 10 FIFO) & User-Group Memberships ──────────
  linkUserToGroup(ownerId: string | number, chatId: string | number): void {
    const ownerKey = this.cleanOwnerKey(ownerId);
    const chatKey = String(chatId || '').trim();
    if (!ownerKey || !chatKey) return;
    const prev = this.data.userKnownGroups[ownerKey] || [];
    const next = [chatKey, ...prev.filter((c) => c !== chatKey)].slice(0, 20);
    if (prev.length === next.length && prev[0] === next[0]) return;
    this.data.userKnownGroups[ownerKey] = next;
    this.persist();
    this.emitMutation({ type: 'user_known_groups', ownerId: ownerKey, groups: [...next] });
  }

  getGroupUserRecents(chatId: string | number, ownerId: string | number): StoredGroupUserRecents | null {
    const chatKey = String(chatId || '').trim();
    const ownerKey = this.cleanOwnerKey(ownerId);
    if (!chatKey || !ownerKey) return null;
    const entry = this.data.groupUserRecents[chatKey]?.[ownerKey];
    if (!entry) return null;
    return {
      ...entry,
      groupTitle: this.data.groupRecents[chatKey]?.groupTitle || entry.groupTitle,
      tracks: [...entry.tracks],
    };
  }

  recordGroupUserRecent(
    chatId: string | number,
    ownerId: string | number,
    groupTitle: string | undefined,
    rawTrack: unknown,
    now = Date.now()
  ): StoredGroupUserRecents | null {
    const chatKey = String(chatId || '').trim();
    const ownerKey = this.cleanOwnerKey(ownerId);
    const track = sanitizePlaylistTrack(rawTrack, now);
    if (!chatKey || !ownerKey || !track) return this.getGroupUserRecents(chatKey, ownerKey);

    if (!this.data.groupUserRecents[chatKey]) {
      this.data.groupUserRecents[chatKey] = {};
    }
    const prev = this.data.groupUserRecents[chatKey][ownerKey];
    const cleanTitle =
      String(
        groupTitle ||
          this.data.groupRecents[chatKey]?.groupTitle ||
          prev?.groupTitle ||
          'Group Recents'
      )
        .trim()
        .slice(0, 80) || 'Group Recents';
    const nextTracks = pushTrackWithLimit(prev?.tracks || [], track, USER_RECENTS_LIMIT);
    const updated: StoredGroupUserRecents = {
      chatId: chatKey,
      groupTitle: cleanTitle,
      ownerId: ownerKey,
      tracks: nextTracks,
      updatedAt: now,
    };
    this.data.groupUserRecents[chatKey][ownerKey] = updated;
    const prevGroups = this.data.userKnownGroups[ownerKey] || [];
    const nextGroups = [chatKey, ...prevGroups.filter((c) => c !== chatKey)].slice(0, 20);
    this.data.userKnownGroups[ownerKey] = nextGroups;
    this.persist();
    this.emitMutation({
      type: 'group_user_recents',
      entry: { ...updated, tracks: [...updated.tracks] },
    });
    this.emitMutation({ type: 'user_known_groups', ownerId: ownerKey, groups: [...nextGroups] });
    return { ...updated, tracks: [...updated.tracks] };
  }

  getAllUserGroupPersonalRecents(ownerId: string | number): StoredGroupUserRecents[] {
    const ownerKey = this.cleanOwnerKey(ownerId);
    if (!ownerKey) return [];
    const results: StoredGroupUserRecents[] = [];
    for (const chatKey of Object.keys(this.data.groupUserRecents)) {
      const entry = this.data.groupUserRecents[chatKey]?.[ownerKey];
      if (entry && entry.tracks.length > 0) {
        results.push({
          ...entry,
          groupTitle: this.data.groupRecents[chatKey]?.groupTitle || entry.groupTitle,
          tracks: [...entry.tracks],
        });
      }
    }
    results.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
    return results;
  }

  getUserKnownGroupRecents(ownerId: string | number, activeChatId?: string | null): StoredGroupRecents[] {
    const ownerKey = this.cleanOwnerKey(ownerId);
    const orderedIds: string[] = [];
    const pushUnique = (cid?: string | null) => {
      const clean = String(cid || '').trim();
      if (clean && !orderedIds.includes(clean)) orderedIds.push(clean);
    };
    pushUnique(activeChatId);
    if (ownerKey) {
      for (const cid of this.data.userKnownGroups[ownerKey] || []) {
        pushUnique(cid);
      }
      for (const chatKey of Object.keys(this.data.groupUserRecents)) {
        if (this.data.groupUserRecents[chatKey]?.[ownerKey]) {
          pushUnique(chatKey);
        }
      }
    }
    const items: StoredGroupRecents[] = [];
    for (const cid of orderedIds) {
      const gr = this.getGroupRecents(cid);
      if (gr) items.push(gr);
    }
    items.sort((a, b) => {
      if (activeChatId && a.chatId === activeChatId) return -1;
      if (activeChatId && b.chatId === activeChatId) return 1;
      return (b.updatedAt || 0) - (a.updatedAt || 0);
    });
    return items;
  }

  // ── Cross-Device Custom Playlists ──────────────────────────────────────────
  listCustomPlaylists(ownerId: string | number): StoredCustomPlaylist[] {
    const key = this.cleanOwnerKey(ownerId);
    if (!key) return [];
    return (this.data.customPlaylists[key] || []).map((pl) => ({
      ...pl,
      tracks: [...pl.tracks],
    }));
  }

  createCustomPlaylist(
    ownerId: string | number,
    name: string,
    description = 'Personal cloud playlist',
    now = Date.now()
  ): { ok: true; playlist: StoredCustomPlaylist } | { ok: false; error: string } {
    const key = this.cleanOwnerKey(ownerId);
    if (!key) return { ok: false, error: 'Missing user identity.' };

    const cleanName = String(name || '').trim().slice(0, 48);
    if (cleanName.length < 2) {
      return { ok: false, error: 'Playlist name must be at least 2 characters.' };
    }

    const existing = this.data.customPlaylists[key] || [];
    if (existing.length >= MAX_CUSTOM_PLAYLISTS_PER_USER) {
      return { ok: false, error: `Maximum ${MAX_CUSTOM_PLAYLISTS_PER_USER} custom playlists reached.` };
    }
    if (existing.some((p) => p.name.toLowerCase() === cleanName.toLowerCase())) {
      return { ok: false, error: 'A playlist with this name already exists.' };
    }

    const playlist: StoredCustomPlaylist = {
      id: this.generateShortId('cpl_'),
      ownerId: key,
      name: cleanName,
      description: String(description || 'Personal cloud playlist').trim().slice(0, 120),
      tracks: [],
      createdAt: new Date(now).toISOString().slice(0, 10),
      updatedAt: now,
    };

    this.data.customPlaylists[key] = [playlist, ...existing];
    this.persist();
    this.emitMutation({
      type: 'custom_playlists',
      ownerId: key,
      playlists: this.listCustomPlaylists(key),
    });
    return { ok: true, playlist: { ...playlist, tracks: [] } };
  }

  addTrackToCustomPlaylist(
    ownerId: string | number,
    playlistId: string,
    rawTrack: unknown,
    now = Date.now()
  ): { ok: true; playlist: StoredCustomPlaylist } | { ok: false; error: string } {
    const key = this.cleanOwnerKey(ownerId);
    const track = sanitizePlaylistTrack(rawTrack, now);
    if (!key || !track) return { ok: false, error: 'Invalid track payload.' };

    const list = this.data.customPlaylists[key] || [];
    const target = list.find((p) => p.id === playlistId);
    if (!target) return { ok: false, error: 'Playlist not found.' };

    const trackKey = normalizeTrackKey(track.vidid, track.title);
    if (target.tracks.some((t) => normalizeTrackKey(t.vidid, t.title) === trackKey)) {
      return { ok: true, playlist: { ...target, tracks: [...target.tracks] } };
    }
    if (target.tracks.length >= MAX_TRACKS_PER_CUSTOM_PLAYLIST) {
      return { ok: false, error: `Playlist limit is ${MAX_TRACKS_PER_CUSTOM_PLAYLIST} tracks.` };
    }

    target.tracks.push(track);
    target.updatedAt = now;
    this.persist();
    this.emitMutation({
      type: 'custom_playlists',
      ownerId: key,
      playlists: this.listCustomPlaylists(key),
    });
    return { ok: true, playlist: { ...target, tracks: [...target.tracks] } };
  }

  removeTrackFromCustomPlaylist(
    ownerId: string | number,
    playlistId: string,
    trackIdOrVidid: string,
    now = Date.now()
  ): { ok: true; playlist: StoredCustomPlaylist } | { ok: false; error: string } {
    const key = this.cleanOwnerKey(ownerId);
    const list = this.data.customPlaylists[key] || [];
    const target = list.find((p) => p.id === playlistId);
    if (!target) return { ok: false, error: 'Playlist not found.' };

    const needle = String(trackIdOrVidid || '').trim();
    const cleanNeedle = needle.startsWith('yt-') ? needle.slice(3) : needle;
    target.tracks = target.tracks.filter(
      (t) => t.id !== needle && t.vidid !== needle && t.vidid !== cleanNeedle
    );
    target.updatedAt = now;
    this.persist();
    this.emitMutation({
      type: 'custom_playlists',
      ownerId: key,
      playlists: this.listCustomPlaylists(key),
    });
    return { ok: true, playlist: { ...target, tracks: [...target.tracks] } };
  }

  deleteCustomPlaylist(ownerId: string | number, playlistId: string): boolean {
    const key = this.cleanOwnerKey(ownerId);
    const list = this.data.customPlaylists[key] || [];
    const next = list.filter((p) => p.id !== playlistId);
    if (next.length === list.length) return false;
    this.data.customPlaylists[key] = next;
    this.persist();
    this.emitMutation({
      type: 'custom_playlists',
      ownerId: key,
      playlists: this.listCustomPlaylists(key),
    });
    return true;
  }

  // ── Shareable Playlists (Custom, User Recents, Group Recents) ─────────────
  createSharedPlaylist(input: {
    kind: PlaylistKind;
    name: string;
    ownerName?: string;
    ownerId?: string;
    sourcePlaylistId?: string;
    sourceChatId?: string;
    tracks: unknown[];
    now?: number;
  }): StoredSharedPlaylist | null {
    const now = input.now ?? Date.now();
    const sanitized: StoredPlaylistTrack[] = [];
    const seen = new Set<string>();
    for (const item of input.tracks || []) {
      const t = sanitizePlaylistTrack(item, now);
      if (!t) continue;
      const k = normalizeTrackKey(t.vidid, t.title);
      if (seen.has(k)) continue;
      seen.add(k);
      sanitized.push(t);
      if (sanitized.length >= MAX_TRACKS_PER_CUSTOM_PLAYLIST) break;
    }
    if (sanitized.length === 0) return null;

    // Evict oldest shared playlists if over global cap
    const keys = Object.keys(this.data.sharedPlaylists);
    if (keys.length >= MAX_SHARED_PLAYLISTS) {
      const sorted = keys.sort(
        (a, b) => (this.data.sharedPlaylists[a]?.createdAt || 0) - (this.data.sharedPlaylists[b]?.createdAt || 0)
      );
      for (const victim of sorted.slice(0, keys.length - MAX_SHARED_PLAYLISTS + 1)) {
        delete this.data.sharedPlaylists[victim];
      }
    }

    let id = this.generateShortId();
    while (this.data.sharedPlaylists[id]) {
      id = this.generateShortId();
    }

    const record: StoredSharedPlaylist = {
      id,
      token: `pl_${id}`,
      kind: input.kind,
      name: String(input.name || 'Shared Playlist').trim().slice(0, 80) || 'Shared Playlist',
      ownerName: String(input.ownerName || 'Ondine Listener').trim().slice(0, 64) || 'Ondine Listener',
      ownerId: input.ownerId ? this.cleanOwnerKey(input.ownerId) : undefined,
      sourcePlaylistId: input.sourcePlaylistId ? String(input.sourcePlaylistId).trim() : undefined,
      sourceChatId: input.sourceChatId ? String(input.sourceChatId).trim() : undefined,
      tracks: sanitized,
      createdAt: now,
    };

    this.data.sharedPlaylists[id] = record;
    this.persist();
    this.emitMutation({
      type: 'shared_playlist',
      shared: { ...record, tracks: [...record.tracks] },
    });
    return { ...record, tracks: [...record.tracks] };
  }

  getSharedPlaylist(rawIdOrUrl: string): StoredSharedPlaylist | null {
    const cleaned = extractSharedPlaylistId(rawIdOrUrl) || String(rawIdOrUrl || '').trim().replace(/^pl_/, '');
    if (!/^[A-Za-z0-9_-]{6,24}$/.test(cleaned)) return null;
    const entry = this.data.sharedPlaylists[cleaned];
    if (!entry) return null;

    // Live-refresh tracks if source custom/recents playlist still exists and has tracks
    let liveTracks = entry.tracks;
    if (entry.kind === 'user_recents' && entry.ownerId) {
      const latest = this.getUserRecents(entry.ownerId);
      if (latest.length > 0) liveTracks = latest;
    } else if (entry.kind === 'group_user_recents' && entry.ownerId && entry.sourceChatId) {
      const latest = this.getGroupUserRecents(entry.sourceChatId, entry.ownerId);
      if (latest && latest.tracks.length > 0) liveTracks = latest.tracks;
    } else if (entry.kind === 'group_recents' && entry.sourceChatId) {
      const latest = this.getGroupRecents(entry.sourceChatId);
      if (latest && latest.tracks.length > 0) liveTracks = latest.tracks;
    } else if (entry.kind === 'custom' && entry.ownerId && entry.sourcePlaylistId) {
      const latest = (this.data.customPlaylists[entry.ownerId] || []).find(
        (p) => p.id === entry.sourcePlaylistId
      );
      if (latest && latest.tracks.length > 0) liveTracks = latest.tracks;
    }

    return {
      ...entry,
      tracks: [...liveTracks],
    };
  }
}

export const playlistStore = new PlaylistStore();
