import assert from 'node:assert/strict';
import test from 'node:test';
import type { Track } from '../types/music';
import {
  CRATE_STORAGE_KEY,
  addTrackToPlaylist,
  createPlaylistItem,
  deletePlaylistById,
  getScopedCrateStorageKey,
  loadCrateState,
  removeTrackFromPlaylist,
  saveCrateState,
  type StorageLike,
} from './crateStorage';

function createMemoryStorage(): StorageLike & { dump: () => Record<string, string> } {
  const map = new Map<string, string>();
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => {
      map.set(k, v);
    },
    dump: () => Object.fromEntries(map.entries()),
  };
}

function makeTrack(id: string, title: string): Track {
  return {
    id,
    vidid: id,
    title,
    artist: 'Test Artist',
    album: 'Test Album',
    duration: 200,
    mood: 'Deep Focus',
    coverUrl: 'https://i.ytimg.com/vi/abc12345678/hqdefault.jpg',
    streamUrl: `/api/music/stream?vidid=${id}`,
    bpm: 100,
    formatLabel: 'Hi-Fi',
    palette: { primary: '#38bdf8', secondary: '#1e3a8a', rippleRgb: '56, 189, 248' },
    waveform: [0.3, 0.5, 0.8],
    lyrics: [{ time: 1, text: 'Heavy lyric line should not bloat storage' }],
  };
}

test('createPlaylistItem, addTrackToPlaylist, removeTrackFromPlaylist, and deletePlaylistById work cleanly', () => {
  const p1 = createPlaylistItem('Late Night Mix', ['yt-1'], new Date('2026-12-03T12:00:00Z'));
  assert.equal(p1.name, 'Late Night Mix');
  assert.equal(p1.createdAt, '2026-12-03');
  assert.deepEqual(p1.trackIds, ['yt-1']);

  const withAdded = addTrackToPlaylist([p1], p1.id, 'yt-2');
  assert.deepEqual(withAdded[0].trackIds, ['yt-1', 'yt-2']);

  // Duplicate add is ignored
  const deduped = addTrackToPlaylist(withAdded, p1.id, 'yt-2');
  assert.deepEqual(deduped[0].trackIds, ['yt-1', 'yt-2']);

  const afterRemove = removeTrackFromPlaylist(deduped, p1.id, 'yt-1');
  assert.deepEqual(afterRemove[0].trackIds, ['yt-2']);

  const afterDelete = deletePlaylistById(afterRemove, p1.id);
  assert.equal(afterDelete.length, 0);
});

test('saveCrateState persists only referenced track snapshots and loadCrateState restores cleanly', () => {
  const storage = createMemoryStorage();
  const t1 = makeTrack('yt-1', 'Song One');
  const t2 = makeTrack('yt-2', 'Song Two');
  const unreferenced = makeTrack('yt-99', 'Unreferenced');
  const pl = createPlaylistItem('Roadtrip', [t1.id]);

  const saved = saveCrateState(
    {
      playlists: [pl],
      likedIds: [t2.id],
      recentIds: [t1.id],
      allTracks: [t1, t2, unreferenced],
    },
    storage
  );
  assert.equal(saved, true);

  const restored = loadCrateState(storage, []);
  assert.equal(restored.playlists.length, 1);
  assert.equal(restored.playlists[0].name, 'Roadtrip');
  assert.deepEqual(restored.playlists[0].trackIds, ['yt-1']);
  assert.deepEqual(restored.likedIds, ['yt-2']);
  assert.deepEqual(restored.recentIds, ['yt-1']);
  assert.deepEqual(
    restored.savedTracks.map((t) => t.id),
    ['yt-1', 'yt-2']
  );
  // Lyrics array stripped for compact storage
  assert.deepEqual(restored.savedTracks[0].lyrics, []);
});

test('loadCrateState gracefully recovers from corrupt JSON in storage', () => {
  const storage = createMemoryStorage();
  storage.setItem(CRATE_STORAGE_KEY, '{not valid json');
  const restored = loadCrateState(storage, []);
  assert.deepEqual(restored, {
    playlists: [],
    likedIds: [],
    recentIds: [],
    savedTracks: [],
  });
});

test('getScopedCrateStorageKey isolates accounts and ignores legacy unscoped ghost recents', () => {
  const storage = createMemoryStorage();
  const ghost = makeTrack('yt-ghost', 'Never Played Song');
  // Legacy v1 key has stale tracks
  saveCrateState(
    { playlists: [], likedIds: [], recentIds: [ghost.id], allTracks: [ghost] },
    storage,
    CRATE_STORAGE_KEY
  );

  const userKey = getScopedCrateStorageKey(123456789);
  assert.equal(userKey, 'ondine.crate.v2.tg_123456789');
  assert.equal(getScopedCrateStorageKey(undefined), 'ondine.crate.v2.guest');

  // Fresh v2 account-scoped load must NOT leak legacy ghost tracks
  const freshUser = loadCrateState(storage, [], userKey);
  assert.deepEqual(freshUser.recentIds, []);
  assert.deepEqual(freshUser.savedTracks, []);
});
