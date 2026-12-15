import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  isValidMongoUri,
  mapMongoCustomPlaylistsDoc,
  mapMongoGroupRecentsDoc,
  mapMongoGroupUserRecentsDoc,
  mapMongoSharedPlaylistDoc,
  mapMongoUserRecentsDoc,
  mapMongoUserSavedTracksDoc,
  parseNumericChatId,
  parseTelegramUserIdFromOwnerKey,
} from './mongoPlaylists';
import { PlaylistStore, type PlaylistMutationEvent } from './playlistStore';

test('isValidMongoUri accepts mongodb and mongodb+srv schemes and rejects blanks/invalid URLs', () => {
  assert.equal(isValidMongoUri('mongodb+srv://user:pass@cluster0.example.mongodb.net/?retryWrites=true'), true);
  assert.equal(isValidMongoUri('mongodb://localhost:27017/LakshmanMusic'), true);
  assert.equal(isValidMongoUri(''), false);
  assert.equal(isValidMongoUri('https://example.com'), false);
  assert.equal(isValidMongoUri('mongodb+srv://has space/db'), false);
});

test('parseTelegramUserIdFromOwnerKey and parseNumericChatId strictly validate numeric IDs', () => {
  assert.equal(parseTelegramUserIdFromOwnerKey('tg_123456789'), 123456789);
  assert.equal(parseTelegramUserIdFromOwnerKey('guest_abc'), null);
  assert.equal(parseTelegramUserIdFromOwnerKey('tg_12;drop'), null);

  assert.equal(parseNumericChatId('-1002489104211'), -1002489104211);
  assert.equal(parseNumericChatId('not-a-chat'), null);
  assert.equal(parseNumericChatId('{"$ne":null}'), null);
});

test('mapMongoUserRecentsDoc maps Python bot user_recents schema and enforces 10-track cap', () => {
  const tracks = Array.from({ length: 14 }, (_, i) => ({
    id: `vid_${i}`,
    vidid: `vid_${i}`,
    title: `Song ${i}`,
    artist: 'Artist',
    duration: 180,
  }));
  const mapped = mapMongoUserRecentsDoc({ user_id: 987654321, tracks, updated_at: 1700000000 });
  assert.ok(mapped);
  assert.equal(mapped.ownerId, 'tg_987654321');
  assert.equal(mapped.tracks.length, 10);
  assert.equal(mapped.tracks[0].title, 'Song 0');
});

test('mapMongoGroupRecentsDoc and mapMongoGroupUserRecentsDoc map Bot docs cleanly', () => {
  const groupDoc = mapMongoGroupRecentsDoc({
    chat_id: -1001234567890,
    group_title: 'Midnight Lounge',
    tracks: Array.from({ length: 20 }, (_, i) => ({
      id: `g_${i}`,
      title: `Group Song ${i}`,
      artist: 'Singer',
      duration: 210,
    })),
    updated_at: 1700000100,
  });
  assert.ok(groupDoc);
  assert.equal(groupDoc.chatId, '-1001234567890');
  assert.equal(groupDoc.groupTitle, 'Midnight Lounge');
  assert.equal(groupDoc.tracks.length, 15);

  const perUserDoc = mapMongoGroupUserRecentsDoc({
    chat_id: -1001234567890,
    user_id: 555666777,
    group_title: 'Midnight Lounge',
    tracks: [{ id: 'u1', title: 'Requested Track', artist: 'Artist', duration: 200 }],
  });
  assert.ok(perUserDoc);
  assert.equal(perUserDoc.ownerId, 'tg_555666777');
  assert.equal(perUserDoc.chatId, '-1001234567890');
  assert.equal(perUserDoc.tracks.length, 1);
});

test('mapMongoCustomPlaylistsDoc and mapMongoSharedPlaylistDoc sanitize and filter malformed records', () => {
  const custom = mapMongoCustomPlaylistsDoc({
    user_id: 111222333,
    playlists: [
      {
        id: 'pl_1',
        name: 'Late Night Vibes',
        description: 'Chill tracks',
        tracks: [{ id: 't1', title: 'Track One', artist: 'A', duration: 190 }],
        createdAt: '2026-12-01',
        updatedAt: 1700000200,
      },
      { id: '', name: 'x', tracks: [] }, // invalid -> skipped
    ],
  });
  assert.ok(custom);
  assert.equal(custom.ownerId, 'tg_111222333');
  assert.equal(custom.playlists.length, 1);
  assert.equal(custom.playlists[0].name, 'Late Night Vibes');

  const shared = mapMongoSharedPlaylistDoc({
    id: 'AbCdEf1234',
    token: 'pl_AbCdEf1234',
    kind: 'group_recents',
    name: 'Group Recents',
    ownerName: 'Aarav',
    tracks: [{ id: 's1', title: 'Shared Song', artist: 'B', duration: 220 }],
    createdAt: 1700000300,
  });
  assert.ok(shared);
  assert.equal(shared.id, 'AbCdEf1234');
  assert.equal(shared.kind, 'group_recents');
  assert.equal(shared.tracks.length, 1);

  assert.equal(mapMongoSharedPlaylistDoc({ id: 'bad id!', tracks: [{ title: 'X' }] }), null);
  assert.equal(mapMongoSharedPlaylistDoc({ id: 'ValidId123', tracks: [] }), null);
});

test('PlaylistStore.hydrateFromExternal merges Mongo docs without firing write-through loops, while mutations emit events', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ondine-mongo-test-'));
  const filePath = path.join(tmpDir, 'playlists.json');
  try {
    const store = new PlaylistStore(filePath);
    const events: PlaylistMutationEvent[] = [];
    store.onMutation((evt) => events.push(evt));

    // Hydrating from MongoDB must NOT trigger write-through mutations
    store.hydrateFromExternal({
      userRecents: {
        tg_420001: [
          {
            id: 'm1',
            vidid: 'm1',
            title: 'Mongo Synced Track',
            artist: 'Bot Artist',
            duration: 215,
            coverUrl: '',
            streamType: 'audio',
            addedAt: Date.now(),
          },
        ],
      },
      sharedPlaylists: {
        MongoShare1: {
          id: 'MongoShare1',
          token: 'pl_MongoShare1',
          kind: 'custom',
          name: 'Bot Shared Mix',
          ownerName: 'Creator',
          tracks: [
            {
              id: 'm1',
              vidid: 'm1',
              title: 'Mongo Synced Track',
              artist: 'Bot Artist',
              duration: 215,
              coverUrl: '',
              streamType: 'audio',
              addedAt: Date.now(),
            },
          ],
          createdAt: Date.now(),
        },
      },
    });

    assert.equal(events.length, 0);
    assert.equal(store.getUserRecents('tg_420001').length, 1);
    assert.equal(store.getSharedPlaylist('MongoShare1')?.name, 'Bot Shared Mix');

    // Now trigger real mutations and confirm write-through events fire
    store.recordUserRecent('tg_420001', { id: 'm2', title: 'New Mini App Track', artist: 'Live' });
    const created = store.createCustomPlaylist('tg_420001', 'Gym Mix');
    assert.equal(created.ok, true);

    // Toggle Saved track (add -> idempotent add -> remove)
    const added = store.toggleUserSavedTrack('tg_420001', { id: 'yt-saved01', vidid: 'saved01', title: 'Midnight Echo', artist: 'Arijit' });
    assert.equal(added.saved, true);
    assert.equal(added.tracks.length, 1);

    const idempotentAdd = store.toggleUserSavedTrack(
      'tg_420001',
      { id: 'yt-saved01', vidid: 'saved01', title: 'Midnight Echo', artist: 'Arijit' },
      undefined,
      Date.now(),
      'add'
    );
    assert.equal(idempotentAdd.saved, true);
    assert.equal(idempotentAdd.tracks.length, 1);

    const toggledOff = store.toggleUserSavedTrack('tg_420001', { id: 'yt-saved01', vidid: 'saved01', title: 'Midnight Echo', artist: 'Arijit' });
    assert.equal(toggledOff.saved, false);
    assert.equal(toggledOff.tracks.length, 0);

    assert.equal(events.some((e) => e.type === 'user_recents'), true);
    assert.equal(events.some((e) => e.type === 'user_saved_tracks'), true);
    assert.equal(events.some((e) => e.type === 'custom_playlists'), true);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('mapMongoUserSavedTracksDoc maps Bot user_saved_tracks doc cleanly', () => {
  const mapped = mapMongoUserSavedTracksDoc({
    user_id: 777888999,
    tracks: [
      { id: 'yt-abc12345678', vidid: 'abc12345678', title: 'Kesariya', artist: 'Arijit', duration: 240 },
    ],
  });
  assert.ok(mapped);
  assert.equal(mapped.ownerId, 'tg_777888999');
  assert.equal(mapped.tracks.length, 1);
  assert.equal(mapped.tracks[0].title, 'Kesariya');
  assert.equal(mapMongoUserSavedTracksDoc(null), null);
});
