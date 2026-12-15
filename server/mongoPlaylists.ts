import { MongoClient, type Db } from 'mongodb';
import {
  GROUP_RECENTS_LIMIT,
  MAX_CUSTOM_PLAYLISTS_PER_USER,
  MAX_SAVED_TRACKS_PER_USER,
  MAX_TRACKS_PER_CUSTOM_PLAYLIST,
  USER_RECENTS_LIMIT,
  sanitizePlaylistTrack,
  type PlaylistKind,
  type PlaylistMutationEvent,
  type PlaylistStore,
  type StoredCustomPlaylist,
  type StoredGroupRecents,
  type StoredGroupUserRecents,
  type StoredPlaylistTrack,
  type StoredSharedPlaylist,
} from './playlistStore';

export const DEFAULT_MONGO_DB_NAME = 'LakshmanMusic';

export function isValidMongoUri(raw?: string | null): boolean {
  const value = String(raw || '').trim();
  return /^mongodb(?:\+srv)?:\/\/\S+$/i.test(value);
}

export function parseTelegramUserIdFromOwnerKey(ownerId: string): number | null {
  const match = /^tg_(\d{3,20})$/.exec(String(ownerId || '').trim());
  if (!match) return null;
  const num = Number(match[1]);
  return Number.isSafeInteger(num) && num > 0 ? num : null;
}

export function parseNumericChatId(chatId: string): number | null {
  const trimmed = String(chatId || '').trim();
  if (!/^-?\d{3,22}$/.test(trimmed)) return null;
  const num = Number(trimmed);
  return Number.isSafeInteger(num) ? num : null;
}

function sanitizeTrackArray(raw: unknown, limit: number): StoredPlaylistTrack[] {
  if (!Array.isArray(raw)) return [];
  const out: StoredPlaylistTrack[] = [];
  for (const item of raw) {
    const clean = sanitizePlaylistTrack(item);
    if (clean) out.push(clean);
    if (out.length >= limit) break;
  }
  return out;
}

export function mapMongoUserRecentsDoc(
  doc: Record<string, unknown> | null | undefined
): { ownerId: string; tracks: StoredPlaylistTrack[] } | null {
  if (!doc || typeof doc !== 'object') return null;
  const rawUid = doc.user_id;
  const rawOwner = typeof doc.owner_id === 'string' ? doc.owner_id.trim() : '';
  let ownerId = '';
  if (typeof rawUid === 'number' && Number.isSafeInteger(rawUid) && rawUid > 0) {
    ownerId = `tg_${rawUid}`;
  } else if (rawOwner && /^[A-Za-z0-9_-]{3,64}$/.test(rawOwner)) {
    ownerId = rawOwner;
  }
  if (!ownerId) return null;
  return {
    ownerId,
    tracks: sanitizeTrackArray(doc.tracks, USER_RECENTS_LIMIT),
  };
}

export function mapMongoUserSavedTracksDoc(
  doc: Record<string, unknown> | null | undefined
): { ownerId: string; tracks: StoredPlaylistTrack[] } | null {
  if (!doc || typeof doc !== 'object') return null;
  const rawUid = doc.user_id;
  const rawOwner = typeof doc.owner_id === 'string' ? doc.owner_id.trim() : '';
  let ownerId = '';
  if (typeof rawUid === 'number' && Number.isSafeInteger(rawUid) && rawUid > 0) {
    ownerId = `tg_${rawUid}`;
  } else if (rawOwner && /^[A-Za-z0-9_-]{3,64}$/.test(rawOwner)) {
    ownerId = rawOwner;
  }
  if (!ownerId) return null;
  return {
    ownerId,
    tracks: sanitizeTrackArray(doc.tracks, MAX_SAVED_TRACKS_PER_USER),
  };
}

export function mapMongoGroupRecentsDoc(
  doc: Record<string, unknown> | null | undefined
): StoredGroupRecents | null {
  if (!doc || typeof doc !== 'object') return null;
  const chatIdRaw = doc.chat_id ?? doc.chatId;
  const chatId = String(chatIdRaw ?? '').trim();
  if (!/^-?\d{3,22}$/.test(chatId)) return null;
  const groupTitle =
    String(doc.group_title ?? doc.groupTitle ?? `Group ${chatId}`)
      .trim()
      .slice(0, 80) || `Group ${chatId}`;
  const updatedAtNum = Number(doc.updated_at ?? doc.updatedAt ?? Date.now());
  return {
    chatId,
    groupTitle,
    tracks: sanitizeTrackArray(doc.tracks, GROUP_RECENTS_LIMIT),
    updatedAt: Number.isFinite(updatedAtNum) && updatedAtNum > 0 ? updatedAtNum : Date.now(),
  };
}

export function mapMongoGroupUserRecentsDoc(
  doc: Record<string, unknown> | null | undefined
): StoredGroupUserRecents | null {
  if (!doc || typeof doc !== 'object') return null;
  const chatId = String(doc.chat_id ?? doc.chatId ?? '').trim();
  if (!/^-?\d{3,22}$/.test(chatId)) return null;
  const rawUid = doc.user_id;
  const rawOwner = typeof doc.owner_id === 'string' ? doc.owner_id.trim() : '';
  let ownerId = '';
  if (typeof rawUid === 'number' && Number.isSafeInteger(rawUid) && rawUid > 0) {
    ownerId = `tg_${rawUid}`;
  } else if (rawOwner && /^[A-Za-z0-9_-]{3,64}$/.test(rawOwner)) {
    ownerId = rawOwner;
  }
  if (!ownerId) return null;
  const groupTitle =
    String(doc.group_title ?? doc.groupTitle ?? `Group ${chatId}`)
      .trim()
      .slice(0, 80) || `Group ${chatId}`;
  const updatedAtNum = Number(doc.updated_at ?? doc.updatedAt ?? Date.now());
  return {
    chatId,
    groupTitle,
    ownerId,
    tracks: sanitizeTrackArray(doc.tracks, USER_RECENTS_LIMIT),
    updatedAt: Number.isFinite(updatedAtNum) && updatedAtNum > 0 ? updatedAtNum : Date.now(),
  };
}

export function mapMongoCustomPlaylistsDoc(
  doc: Record<string, unknown> | null | undefined
): { ownerId: string; playlists: StoredCustomPlaylist[] } | null {
  if (!doc || typeof doc !== 'object') return null;
  const rawUid = doc.user_id;
  const rawOwner = typeof doc.owner_id === 'string' ? doc.owner_id.trim() : '';
  let ownerId = '';
  if (typeof rawUid === 'number' && Number.isSafeInteger(rawUid) && rawUid > 0) {
    ownerId = `tg_${rawUid}`;
  } else if (rawOwner && /^[A-Za-z0-9_-]{3,64}$/.test(rawOwner)) {
    ownerId = rawOwner;
  }
  if (!ownerId) return null;

  const rawList = Array.isArray(doc.playlists) ? doc.playlists : [];
  const playlists: StoredCustomPlaylist[] = [];
  for (const item of rawList) {
    if (!item || typeof item !== 'object') continue;
    const obj = item as Record<string, unknown>;
    const id = String(obj.id || '').trim().slice(0, 48);
    const name = String(obj.name || '').trim().slice(0, 48);
    if (!id || name.length < 2) continue;
    const updatedNum = Number(obj.updatedAt ?? Date.now());
    playlists.push({
      id,
      ownerId,
      name,
      description: String(obj.description || 'Personal cloud playlist').trim().slice(0, 120),
      tracks: sanitizeTrackArray(obj.tracks, MAX_TRACKS_PER_CUSTOM_PLAYLIST),
      createdAt:
        typeof obj.createdAt === 'string' && obj.createdAt
          ? obj.createdAt.slice(0, 20)
          : new Date().toISOString().slice(0, 10),
      updatedAt: Number.isFinite(updatedNum) && updatedNum > 0 ? updatedNum : Date.now(),
    });
    if (playlists.length >= MAX_CUSTOM_PLAYLISTS_PER_USER) break;
  }
  return { ownerId, playlists };
}

export function mapMongoSharedPlaylistDoc(
  doc: Record<string, unknown> | null | undefined
): StoredSharedPlaylist | null {
  if (!doc || typeof doc !== 'object') return null;
  const id = String(doc.id || '').trim();
  if (!/^[A-Za-z0-9_-]{6,24}$/.test(id)) return null;
  const kindRaw = String(doc.kind || 'custom');
  const kind: PlaylistKind =
    kindRaw === 'user_recents' ||
    kindRaw === 'group_recents' ||
    kindRaw === 'group_user_recents'
      ? kindRaw
      : 'custom';
  const tracks = sanitizeTrackArray(doc.tracks, MAX_TRACKS_PER_CUSTOM_PLAYLIST);
  if (tracks.length === 0) return null;
  const createdNum = Number(doc.createdAt ?? Date.now());
  return {
    id,
    token: String(doc.token || `pl_${id}`).slice(0, 32),
    kind,
    name: String(doc.name || 'Shared Playlist').trim().slice(0, 80) || 'Shared Playlist',
    ownerName: String(doc.ownerName || 'Ondine Listener').trim().slice(0, 64) || 'Ondine Listener',
    ownerId: typeof doc.ownerId === 'string' && doc.ownerId ? doc.ownerId.slice(0, 64) : undefined,
    sourcePlaylistId:
      typeof doc.sourcePlaylistId === 'string' && doc.sourcePlaylistId
        ? doc.sourcePlaylistId.slice(0, 64)
        : undefined,
    sourceChatId:
      typeof doc.sourceChatId === 'string' && doc.sourceChatId
        ? doc.sourceChatId.slice(0, 32)
        : undefined,
    tracks,
    createdAt: Number.isFinite(createdNum) && createdNum > 0 ? createdNum : Date.now(),
  };
}

export class MongoPlaylistBridge {
  private client: MongoClient | null = null;
  private db: Db | null = null;
  private connected = false;
  private unsubscribeStore: (() => void) | null = null;
  private readonly lastRefreshByKey = new Map<string, number>();

  isConnected(): boolean {
    return this.connected && this.db !== null;
  }

  async init(store: PlaylistStore): Promise<boolean> {
    const uri = (process.env.MONGO_DB_URI || '').trim();
    if (!isValidMongoUri(uri)) {
      return false;
    }

    const dbName = (process.env.MONGO_DB_NAME || DEFAULT_MONGO_DB_NAME).trim() || DEFAULT_MONGO_DB_NAME;

    try {
      const client = new MongoClient(uri, {
        serverSelectionTimeoutMS: 6000,
        connectTimeoutMS: 6000,
        maxPoolSize: 5,
      });
      await client.connect();
      const db = client.db(dbName);
      await db.command({ ping: 1 });

      this.client = client;
      this.db = db;
      this.connected = true;

      await this.hydrateAll(store);

      // Attach write-through persistence listener to PlaylistStore
      if (this.unsubscribeStore) {
        this.unsubscribeStore();
      }
      this.unsubscribeStore = store.onMutation((event) => {
        void this.writeMutation(event);
      });

      console.log(`Ondine MongoDB playlist sync connected (database: ${dbName}).`);
      return true;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'connection error';
      console.warn(`Ondine MongoDB sync unavailable (${msg}); using local playlist store fallback.`);
      this.connected = false;
      this.db = null;
      return false;
    }
  }

  private async hydrateAll(store: PlaylistStore): Promise<void> {
    if (!this.db) return;

    const [
      userRecentsDocs,
      userSavedDocs,
      groupRecentsDocs,
      groupUserRecentsDocs,
      customDocs,
      sharedDocs,
      knownGroupDocs,
    ] = await Promise.all([
      this.db.collection('user_recents').find({}).limit(2000).toArray(),
      this.db.collection('user_saved_tracks').find({}).limit(2000).toArray(),
      this.db.collection('group_recents').find({}).limit(1000).toArray(),
      this.db.collection('group_user_recents').find({}).limit(4000).toArray(),
      this.db.collection('user_custom_playlists').find({}).limit(2000).toArray(),
      this.db.collection('shared_playlists').find({}).sort({ createdAt: -1 }).limit(2000).toArray(),
      this.db.collection('user_known_groups').find({}).limit(2000).toArray(),
    ]);

    const userRecents: Record<string, StoredPlaylistTrack[]> = {};
    for (const doc of userRecentsDocs) {
      const mapped = mapMongoUserRecentsDoc(doc as Record<string, unknown>);
      if (mapped) userRecents[mapped.ownerId] = mapped.tracks;
    }

    const userSavedTracks: Record<string, StoredPlaylistTrack[]> = {};
    for (const doc of userSavedDocs) {
      const mapped = mapMongoUserSavedTracksDoc(doc as Record<string, unknown>);
      if (mapped) userSavedTracks[mapped.ownerId] = mapped.tracks;
    }

    const groupRecents: Record<string, StoredGroupRecents> = {};
    for (const doc of groupRecentsDocs) {
      const mapped = mapMongoGroupRecentsDoc(doc as Record<string, unknown>);
      if (mapped) groupRecents[mapped.chatId] = mapped;
    }

    const groupUserRecents: Record<string, Record<string, StoredGroupUserRecents>> = {};
    for (const doc of groupUserRecentsDocs) {
      const mapped = mapMongoGroupUserRecentsDoc(doc as Record<string, unknown>);
      if (mapped) {
        if (!groupUserRecents[mapped.chatId]) groupUserRecents[mapped.chatId] = {};
        groupUserRecents[mapped.chatId][mapped.ownerId] = mapped;
      }
    }

    const customPlaylists: Record<string, StoredCustomPlaylist[]> = {};
    for (const doc of customDocs) {
      const mapped = mapMongoCustomPlaylistsDoc(doc as Record<string, unknown>);
      if (mapped) customPlaylists[mapped.ownerId] = mapped.playlists;
    }

    const sharedPlaylists: Record<string, StoredSharedPlaylist> = {};
    for (const doc of sharedDocs) {
      const mapped = mapMongoSharedPlaylistDoc(doc as Record<string, unknown>);
      if (mapped) sharedPlaylists[mapped.id] = mapped;
    }

    const userKnownGroups: Record<string, string[]> = {};
    for (const doc of knownGroupDocs) {
      const obj = doc as Record<string, unknown>;
      const ownerId = typeof obj.owner_id === 'string' ? obj.owner_id.trim() : '';
      const groups = Array.isArray(obj.groups)
        ? obj.groups.map((g) => String(g || '').trim()).filter((g) => /^-?\d{3,22}$/.test(g))
        : [];
      if (ownerId && groups.length > 0) {
        userKnownGroups[ownerId] = groups.slice(0, 20);
      }
    }

    store.hydrateFromExternal({
      userRecents,
      userSavedTracks,
      groupRecents,
      groupUserRecents,
      userKnownGroups,
      customPlaylists,
      sharedPlaylists,
    });
  }

  /**
   * Pull fresh Bot-side MongoDB documents for an active user/group (throttled to every 4s per key)
   * so commands run in Telegram Bot appear in the Mini App even if the HTTP bridge missed a call.
   */
  async refreshOwnerContext(
    store: PlaylistStore,
    ownerId?: string | null,
    chatId?: string | null
  ): Promise<void> {
    if (!this.isConnected() || !this.db) return;
    const key = `${ownerId || ''}|${chatId || ''}`;
    const now = Date.now();
    if (now - (this.lastRefreshByKey.get(key) || 0) < 4000) {
      return;
    }
    this.lastRefreshByKey.set(key, now);

    try {
      const snapshot: Parameters<PlaylistStore['hydrateFromExternal']>[0] = {};
      const tasks: Promise<void>[] = [];

      if (ownerId) {
        const tgUid = parseTelegramUserIdFromOwnerKey(ownerId);
        const ownerFilter = tgUid !== null ? { user_id: tgUid } : { owner_id: String(ownerId) };

        tasks.push(
          this.db
            .collection('user_recents')
            .findOne(ownerFilter)
            .then((doc) => {
              const mapped = mapMongoUserRecentsDoc(doc as Record<string, unknown> | null);
              if (mapped) {
                snapshot.userRecents = { [mapped.ownerId]: mapped.tracks };
              }
            })
        );
        tasks.push(
          this.db
            .collection('user_saved_tracks')
            .findOne(ownerFilter)
            .then((doc) => {
              const mapped = mapMongoUserSavedTracksDoc(doc as Record<string, unknown> | null);
              if (mapped) {
                snapshot.userSavedTracks = { [mapped.ownerId]: mapped.tracks };
              }
            })
        );
        tasks.push(
          this.db
            .collection('user_custom_playlists')
            .findOne(ownerFilter)
            .then((doc) => {
              const mapped = mapMongoCustomPlaylistsDoc(doc as Record<string, unknown> | null);
              if (mapped) {
                snapshot.customPlaylists = { [mapped.ownerId]: mapped.playlists };
              }
            })
        );
        tasks.push(
          this.db
            .collection('group_user_recents')
            .find(ownerFilter)
            .limit(20)
            .toArray()
            .then((docs) => {
              for (const doc of docs) {
                const mapped = mapMongoGroupUserRecentsDoc(doc as Record<string, unknown>);
                if (mapped) {
                  if (!snapshot.groupUserRecents) snapshot.groupUserRecents = {};
                  if (!snapshot.groupUserRecents[mapped.chatId]) {
                    snapshot.groupUserRecents[mapped.chatId] = {};
                  }
                  snapshot.groupUserRecents[mapped.chatId][mapped.ownerId] = mapped;
                }
              }
            })
        );
      }

      const numChatId = chatId ? parseNumericChatId(chatId) : null;
      if (numChatId !== null) {
        tasks.push(
          this.db
            .collection('group_recents')
            .findOne({ chat_id: numChatId })
            .then((doc) => {
              const mapped = mapMongoGroupRecentsDoc(doc as Record<string, unknown> | null);
              if (mapped) {
                snapshot.groupRecents = { [mapped.chatId]: mapped };
              }
            })
        );
      }

      await Promise.all(tasks);

      if (numChatId === null && snapshot.groupUserRecents) {
        const discoveredChatIds = Object.keys(snapshot.groupUserRecents)
          .map((cid) => parseNumericChatId(cid))
          .filter((n): n is number => n !== null)
          .slice(0, 15);
        if (discoveredChatIds.length > 0) {
          const grpDocs = await this.db
            .collection('group_recents')
            .find({ chat_id: { $in: discoveredChatIds } })
            .limit(15)
            .toArray();
          for (const doc of grpDocs) {
            const mapped = mapMongoGroupRecentsDoc(doc as Record<string, unknown>);
            if (mapped) {
              if (!snapshot.groupRecents) snapshot.groupRecents = {};
              snapshot.groupRecents[mapped.chatId] = mapped;
            }
          }
        }
      }

      store.hydrateFromExternal(snapshot);
    } catch {
      // Non-fatal: keep serving existing in-memory store
    }
  }

  async refreshSharedPlaylist(store: PlaylistStore, shareId: string): Promise<void> {
    if (!this.isConnected() || !this.db) return;
    const cleanId = String(shareId || '').trim().replace(/^pl_/, '');
    if (!/^[A-Za-z0-9_-]{6,24}$/.test(cleanId)) return;
    try {
      const doc = await this.db.collection('shared_playlists').findOne({ id: cleanId });
      const mapped = mapMongoSharedPlaylistDoc(doc as Record<string, unknown> | null);
      if (mapped) {
        store.hydrateFromExternal({ sharedPlaylists: { [mapped.id]: mapped } });
      }
    } catch {
      // Non-fatal
    }
  }

  private async writeMutation(event: PlaylistMutationEvent): Promise<void> {
    if (!this.isConnected() || !this.db) return;
    const now = Date.now();
    try {
      switch (event.type) {
        case 'user_recents': {
          const tgUid = parseTelegramUserIdFromOwnerKey(event.ownerId);
          if (tgUid !== null) {
            await this.db.collection('user_recents').updateOne(
              { user_id: tgUid },
              { $set: { user_id: tgUid, tracks: event.tracks, updated_at: now } },
              { upsert: true }
            );
          } else {
            await this.db.collection('user_recents').updateOne(
              { owner_id: event.ownerId },
              { $set: { owner_id: event.ownerId, tracks: event.tracks, updated_at: now } },
              { upsert: true }
            );
          }
          break;
        }
        case 'user_saved_tracks': {
          const tgUid = parseTelegramUserIdFromOwnerKey(event.ownerId);
          if (tgUid !== null) {
            await this.db.collection('user_saved_tracks').updateOne(
              { user_id: tgUid },
              { $set: { user_id: tgUid, tracks: event.tracks, updated_at: now } },
              { upsert: true }
            );
          } else {
            await this.db.collection('user_saved_tracks').updateOne(
              { owner_id: event.ownerId },
              { $set: { owner_id: event.ownerId, tracks: event.tracks, updated_at: now } },
              { upsert: true }
            );
          }
          break;
        }
        case 'group_recents': {
          const numCid = parseNumericChatId(event.group.chatId);
          if (numCid === null) return;
          await this.db.collection('group_recents').updateOne(
            { chat_id: numCid },
            {
              $set: {
                chat_id: numCid,
                group_title: event.group.groupTitle,
                tracks: event.group.tracks,
                updated_at: event.group.updatedAt || now,
              },
            },
            { upsert: true }
          );
          break;
        }
        case 'group_user_recents': {
          const numCid = parseNumericChatId(event.entry.chatId);
          const tgUid = parseTelegramUserIdFromOwnerKey(event.entry.ownerId);
          if (numCid === null) return;
          if (tgUid !== null) {
            await this.db.collection('group_user_recents').updateOne(
              { chat_id: numCid, user_id: tgUid },
              {
                $set: {
                  chat_id: numCid,
                  user_id: tgUid,
                  group_title: event.entry.groupTitle,
                  tracks: event.entry.tracks,
                  updated_at: event.entry.updatedAt || now,
                },
              },
              { upsert: true }
            );
          } else {
            await this.db.collection('group_user_recents').updateOne(
              { chat_id: numCid, owner_id: event.entry.ownerId },
              {
                $set: {
                  chat_id: numCid,
                  owner_id: event.entry.ownerId,
                  group_title: event.entry.groupTitle,
                  tracks: event.entry.tracks,
                  updated_at: event.entry.updatedAt || now,
                },
              },
              { upsert: true }
            );
          }
          break;
        }
        case 'user_known_groups': {
          await this.db.collection('user_known_groups').updateOne(
            { owner_id: event.ownerId },
            { $set: { owner_id: event.ownerId, groups: event.groups, updated_at: now } },
            { upsert: true }
          );
          break;
        }
        case 'custom_playlists': {
          const tgUid = parseTelegramUserIdFromOwnerKey(event.ownerId);
          if (tgUid !== null) {
            await this.db.collection('user_custom_playlists').updateOne(
              { user_id: tgUid },
              { $set: { user_id: tgUid, playlists: event.playlists, updated_at: now } },
              { upsert: true }
            );
          } else {
            await this.db.collection('user_custom_playlists').updateOne(
              { owner_id: event.ownerId },
              { $set: { owner_id: event.ownerId, playlists: event.playlists, updated_at: now } },
              { upsert: true }
            );
          }
          break;
        }
        case 'shared_playlist': {
          await this.db.collection('shared_playlists').updateOne(
            { id: event.shared.id },
            { $set: event.shared },
            { upsert: true }
          );
          break;
        }
      }
    } catch {
      // Never crash request handlers on transient DB network blips
    }
  }

  async close(): Promise<void> {
    if (this.unsubscribeStore) {
      this.unsubscribeStore();
      this.unsubscribeStore = null;
    }
    this.connected = false;
    this.db = null;
    if (this.client) {
      try {
        await this.client.close();
      } catch {
        // Ignore
      }
      this.client = null;
    }
  }
}

export const mongoPlaylistBridge = new MongoPlaylistBridge();
