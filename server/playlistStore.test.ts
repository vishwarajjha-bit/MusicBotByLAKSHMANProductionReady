import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  GROUP_RECENTS_LIMIT,
  PlaylistStore,
  USER_RECENTS_LIMIT,
  buildPlaylistShareUrls,
  extractSharedPlaylistId,
} from './playlistStore';

function makeTempStore(): { store: PlaylistStore; filePath: string } {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ondine-playlists-'));
  const filePath = path.join(dir, 'playlists.json');
  return { store: new PlaylistStore(filePath), filePath };
}

test('user recents strictly enforces 10-track FIFO eviction and deduplication', () => {
  const { store } = makeTempStore();
  for (let i = 1; i <= 12; i += 1) {
    store.recordUserRecent('user_42', {
      vidid: `vid_${String(i).padStart(7, '0')}`,
      title: `Song ${i}`,
      artist: 'Artist',
      duration: 180,
    }, 1000 + i);
  }

  const list = store.getUserRecents('user_42');
  assert.equal(list.length, USER_RECENTS_LIMIT);
  assert.equal(list[0].title, 'Song 12');
  assert.equal(list[9].title, 'Song 3'); // Song 1 and Song 2 evicted from tail

  // Re-requesting Song 5 moves it to top without duplicating
  store.recordUserRecent('user_42', {
    vidid: 'vid_0000005',
    title: 'Song 5',
    artist: 'Artist',
    duration: 180,
  }, 2000);
  const deduped = store.getUserRecents('user_42');
  assert.equal(deduped.length, 10);
  assert.equal(deduped[0].title, 'Song 5');
});

test('group recents strictly enforces 15-track FIFO eviction per group', () => {
  const { store } = makeTempStore();
  for (let i = 1; i <= 18; i += 1) {
    store.recordGroupRecent('-100999888', 'Midnight Squad', {
      vidid: `grp_${String(i).padStart(7, '0')}`,
      title: `Track ${i}`,
      artist: 'DJ',
      duration: 210,
    }, 5000 + i);
  }

  const rec = store.getGroupRecents('-100999888');
  assert.ok(rec);
  assert.equal(rec.groupTitle, 'Midnight Squad');
  assert.equal(rec.tracks.length, GROUP_RECENTS_LIMIT);
  assert.equal(rec.tracks[0].title, 'Track 18');
  assert.equal(rec.tracks[14].title, 'Track 4'); // Tracks 1, 2, 3 evicted
});

test('custom playlists persist across reloads (cross-device sync) and support sharing', () => {
  const { store, filePath } = makeTempStore();
  const created = store.createCustomPlaylist('tg_777', 'Roadtrip Vibes');
  assert.equal(created.ok, true);
  if (!created.ok) return;

  const added1 = store.addTrackToCustomPlaylist('tg_777', created.playlist.id, {
    vidid: 'dQw4w9WgXcQ',
    title: 'Never Gonna Give You Up',
    artist: 'Rick Astley',
    duration: 213,
  });
  assert.equal(added1.ok, true);

  const shared = store.createSharedPlaylist({
    kind: 'custom',
    name: created.playlist.name,
    ownerName: 'Rohan',
    ownerId: 'tg_777',
    sourcePlaylistId: created.playlist.id,
    tracks: added1.ok ? added1.playlist.tracks : [],
  });
  assert.ok(shared);

  // Simulate another device / server restart reading from disk
  const reloaded = new PlaylistStore(filePath);
  const playlists = reloaded.listCustomPlaylists('tg_777');
  assert.equal(playlists.length, 1);
  assert.equal(playlists[0].name, 'Roadtrip Vibes');
  assert.equal(playlists[0].tracks.length, 1);

  const fetchedShared = reloaded.getSharedPlaylist(shared.token);
  assert.ok(fetchedShared);
  assert.equal(fetchedShared.tracks.length, 1);
  assert.equal(fetchedShared.tracks[0].vidid, 'dQw4w9WgXcQ');

  // Share URL extraction handles Telegram start, startapp, query, and bare tokens
  const urls = buildPlaylistShareUrls({
    shareId: shared.id,
    botUsername: 'OndineMusicBot',
    miniAppShortName: 'player',
  });
  assert.equal(urls.playCommand, `/play https://t.me/OndineMusicBot?start=${shared.token}`);
  assert.equal(extractSharedPlaylistId(urls.telegramLink), shared.id);
  assert.equal(extractSharedPlaylistId(urls.miniAppLink), shared.id);
  assert.equal(extractSharedPlaylistId(shared.token), shared.id);
});

test('per-group user recents enforce 10-track FIFO per group and surface user known Group Recents from DM', () => {
  const { store, filePath } = makeTempStore();
  for (let i = 1; i <= 12; i += 1) {
    const track = {
      vidid: `g1_${String(i).padStart(8, '0')}`,
      title: `Group1 Song ${i}`,
      artist: 'Member',
      duration: 195,
    };
    store.recordGroupRecent('-100111222', 'Chill Lounge', track, 1000 + i);
    store.recordGroupUserRecent('-100111222', 'tg_555', 'Chill Lounge', track, 1000 + i);
  }
  store.recordGroupRecent(
    '-100333444',
    'Night Beats',
    { vidid: 'g2_00000001', title: 'Other Group Track', artist: 'DJ', duration: 200 },
    2000
  );
  store.linkUserToGroup('tg_555', '-100333444');

  const perGroup = store.getGroupUserRecents('-100111222', 'tg_555');
  assert.ok(perGroup);
  assert.equal(perGroup.tracks.length, USER_RECENTS_LIMIT);
  assert.equal(perGroup.tracks[0].title, 'Group1 Song 12');
  assert.equal(perGroup.tracks[9].title, 'Group1 Song 3');

  // Another user in the same group has an isolated personal list
  assert.equal(store.getGroupUserRecents('-100111222', 'tg_999'), null);

  // Sharing per-group personal recents works and live-refreshes across reload
  const sharedGroupUser = store.createSharedPlaylist({
    kind: 'group_user_recents',
    name: 'My Requests · Chill Lounge',
    ownerName: 'Aarav',
    ownerId: 'tg_555',
    sourceChatId: '-100111222',
    tracks: perGroup.tracks,
  });
  assert.ok(sharedGroupUser);

  const reloaded = new PlaylistStore(filePath);
  const dmGroupRecents = reloaded.getUserKnownGroupRecents('tg_555', null);
  assert.equal(dmGroupRecents.length, 2);
  assert.equal(dmGroupRecents[0].chatId, '-100333444'); // Most recently updated first
  assert.equal(dmGroupRecents[1].chatId, '-100111222');

  const allPersonalGroups = reloaded.getAllUserGroupPersonalRecents('tg_555');
  assert.equal(allPersonalGroups.length, 1);
  assert.equal(allPersonalGroups[0].groupTitle, 'Chill Lounge');
  assert.equal(allPersonalGroups[0].tracks.length, 10);

  const resolvedShared = reloaded.getSharedPlaylist(sharedGroupUser.token);
  assert.ok(resolvedShared);
  assert.equal(resolvedShared.kind, 'group_user_recents');
  assert.equal(resolvedShared.tracks.length, 10);
});

