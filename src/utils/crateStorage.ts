import type { Playlist, Track } from '../types/music';

export const CRATE_STORAGE_KEY = 'ondine.crate.v1';
const MAX_SAVED_TRACKS = 140;

export function getScopedCrateStorageKey(userId?: number | null): string {
  if (typeof userId === 'number' && Number.isFinite(userId) && userId > 0) {
    return `ondine.crate.v2.tg_${Math.floor(userId)}`;
  }
  return 'ondine.crate.v2.guest';
}

export interface PersistedCrateState {
  playlists: Playlist[];
  likedIds: string[];
  recentIds: string[];
  savedTracks: Track[];
}

export interface StorageLike {
  getItem: (key: string) => string | null;
  setItem: (key: string, value: string) => void;
}

function getDefaultStorage(override?: StorageLike | null): StorageLike | null {
  if (override !== undefined) return override;
  if (typeof window !== 'undefined' && window.localStorage) {
    return window.localStorage;
  }
  return null;
}

function isValidTrack(raw: unknown): raw is Track {
  if (!raw || typeof raw !== 'object') return false;
  const obj = raw as Record<string, unknown>;
  return (
    typeof obj.id === 'string' &&
    obj.id.length > 0 &&
    obj.id !== 'idle' &&
    typeof obj.title === 'string' &&
    obj.title.length > 0 &&
    typeof obj.artist === 'string' &&
    typeof obj.duration === 'number' &&
    Array.isArray(obj.waveform)
  );
}

function isValidPlaylist(raw: unknown): raw is Playlist {
  if (!raw || typeof raw !== 'object') return false;
  const obj = raw as Record<string, unknown>;
  return (
    typeof obj.id === 'string' &&
    obj.id.length > 0 &&
    typeof obj.name === 'string' &&
    obj.name.trim().length > 0 &&
    Array.isArray(obj.trackIds)
  );
}

export function loadCrateState(
  storageOverride?: StorageLike | null,
  fallbackPlaylists: Playlist[] = [],
  storageKey: string = CRATE_STORAGE_KEY
): PersistedCrateState {
  const empty: PersistedCrateState = {
    playlists: fallbackPlaylists,
    likedIds: [],
    recentIds: [],
    savedTracks: [],
  };
  const storage = getDefaultStorage(storageOverride);
  if (!storage) return empty;

  try {
    const raw = storage.getItem(storageKey);
    if (!raw) return empty;
    const parsed = JSON.parse(raw) as Partial<PersistedCrateState>;
    const playlists = Array.isArray(parsed.playlists)
      ? parsed.playlists.filter(isValidPlaylist).map((pl) => ({
          id: pl.id,
          name: pl.name.trim(),
          description: typeof pl.description === 'string' ? pl.description : 'Personal Ondine playlist.',
          trackIds: Array.from(
            new Set(pl.trackIds.filter((id): id is string => typeof id === 'string' && id !== 'idle'))
          ),
          createdAt:
            typeof pl.createdAt === 'string' && pl.createdAt
              ? pl.createdAt
              : new Date().toISOString().slice(0, 10),
        }))
      : fallbackPlaylists;
    const likedIds = Array.isArray(parsed.likedIds)
      ? Array.from(
          new Set(parsed.likedIds.filter((id): id is string => typeof id === 'string' && id !== 'idle'))
        )
      : [];
    const recentIds = Array.isArray(parsed.recentIds)
      ? Array.from(
          new Set(
            parsed.recentIds.filter((id): id is string => typeof id === 'string' && id !== 'idle')
          )
        ).slice(0, 20)
      : [];
    const savedTracks = Array.isArray(parsed.savedTracks)
      ? parsed.savedTracks.filter(isValidTrack).slice(0, MAX_SAVED_TRACKS)
      : [];

    return { playlists, likedIds, recentIds, savedTracks };
  } catch {
    return empty;
  }
}

export function saveCrateState(
  state: {
    playlists: Playlist[];
    likedIds: string[];
    recentIds: string[];
    allTracks: Track[];
  },
  storageOverride?: StorageLike | null,
  storageKey: string = CRATE_STORAGE_KEY
): boolean {
  const storage = getDefaultStorage(storageOverride);
  if (!storage) return false;

  const referencedIds = new Set<string>([
    ...state.likedIds,
    ...state.recentIds,
    ...state.playlists.flatMap((pl) => pl.trackIds),
  ]);
  const savedTracks: Track[] = [];
  const seen = new Set<string>();
  for (const track of state.allTracks) {
    if (!track || track.id === 'idle' || seen.has(track.id)) continue;
    if (!referencedIds.has(track.id)) continue;
    seen.add(track.id);
    // Keep serialized snapshot lightweight (lyrics are fetched on demand)
    savedTracks.push({
      ...track,
      lyrics: [],
    });
    if (savedTracks.length >= MAX_SAVED_TRACKS) break;
  }

  const payload: PersistedCrateState = {
    playlists: state.playlists,
    likedIds: state.likedIds.slice(0, 200),
    recentIds: state.recentIds.slice(0, 20),
    savedTracks,
  };

  try {
    storage.setItem(storageKey, JSON.stringify(payload));
    return true;
  } catch {
    return false;
  }
}

export function createPlaylistItem(
  name: string,
  initialTrackIds: string[] = [],
  nowDate: Date = new Date()
): Playlist {
  const cleanTrackIds = Array.from(
    new Set(initialTrackIds.filter((id) => Boolean(id) && id !== 'idle'))
  );
  return {
    id: `pl-${nowDate.getTime()}-${Math.random().toString(36).slice(2, 6)}`,
    name: name.trim(),
    description: 'Personal Ondine playlist.',
    trackIds: cleanTrackIds,
    createdAt: nowDate.toISOString().slice(0, 10),
  };
}

export function addTrackToPlaylist(
  playlists: Playlist[],
  playlistId: string,
  trackId: string
): Playlist[] {
  if (!trackId || trackId === 'idle') return playlists;
  return playlists.map((pl) =>
    pl.id === playlistId && !pl.trackIds.includes(trackId)
      ? { ...pl, trackIds: [...pl.trackIds, trackId] }
      : pl
  );
}

export function removeTrackFromPlaylist(
  playlists: Playlist[],
  playlistId: string,
  trackId: string
): Playlist[] {
  return playlists.map((pl) =>
    pl.id === playlistId
      ? { ...pl, trackIds: pl.trackIds.filter((id) => id !== trackId) }
      : pl
  );
}

export function deletePlaylistById(playlists: Playlist[], playlistId: string): Playlist[] {
  return playlists.filter((pl) => pl.id !== playlistId);
}
