import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  buildYtdlpAuthArgs,
  canonicalizeQuery,
  detectAudioContentType,
  extractMirrorDownloadUrl,
  extractYoutubeId,
  findYoutubeCookiesFile,
  hasTitleConflict,
  isCompilationTitle,
  isTrackCachedOnDisk,
  normalizeTitleKey,
  pickHomeCategoryQuery,
  prefetchMediaTrack,
} from './musicRacer';
import { applyVcControlAndEnqueue, upsertBotVcState } from './vcStore';

test('extractYoutubeId handles watch, &v=, shorts, live, and youtu.be links', () => {
  assert.equal(extractYoutubeId('https://www.youtube.com/watch?si=abc&v=dQw4w9WgXcQ'), 'dQw4w9WgXcQ');
  assert.equal(extractYoutubeId('https://youtu.be/dQw4w9WgXcQ?t=12'), 'dQw4w9WgXcQ');
  assert.equal(extractYoutubeId('https://youtube.com/shorts/dQw4w9WgXcQ?feature=share'), 'dQw4w9WgXcQ');
  assert.equal(extractYoutubeId('https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=RD1'), 'dQw4w9WgXcQ');
  assert.equal(extractYoutubeId('just a song name'), null);
});

test('canonicalizeQuery preserves watch URL cleanly without splitting on &v=', () => {
  assert.equal(
    canonicalizeQuery('https://www.youtube.com/watch?si=xyz123&v=dQw4w9WgXcQ'),
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
  );
  assert.equal(
    normalizeTitleKey('Tere Vaaste (Official Audio) [4K] | Zara Hatke Zara Bachke'),
    'tere vaaste'
  );
  assert.equal(isCompilationTitle('Arijit Singh Best Of 2024 Nonstop Jukebox'), true);
  assert.equal(isCompilationTitle('Apna Bana Le (Official Audio)'), false);
  const excluded = new Set(['kesariya']);
  assert.equal(
    hasTitleConflict(
      normalizeTitleKey('New Romantic Mix | Kesariya Song 2024'),
      excluded,
      'New Romantic Mix | Kesariya Song 2024'
    ),
    true
  );
});

test('pickHomeCategoryQuery rotates queries cleanly across refresh cursors', () => {
  const q0 = pickHomeCategoryQuery(0, 0);
  const q1 = pickHomeCategoryQuery(0, 1);
  const q2 = pickHomeCategoryQuery(0, 2);
  assert.notEqual(q0, q1);
  assert.notEqual(q1, q2);
});

test('extractMirrorDownloadUrl extracts nested, relative, and formats[] media URLs', () => {
  assert.equal(
    extractMirrorDownloadUrl({ download_url: 'https://cdn.example.com/song.m4a' }),
    'https://cdn.example.com/song.m4a'
  );
  assert.equal(
    extractMirrorDownloadUrl({ result: { stream_url: 'https://cdn.example.com/alt.mp3' } }),
    'https://cdn.example.com/alt.mp3'
  );
  assert.equal(
    extractMirrorDownloadUrl(
      {
        download_url: '/api/platform/stream?url=fallback',
        formats: [
          { type: 'video', quality: '1080p', ext: 'mp4', has_audio: false, url: '/api/platform/stream?q=1080' },
          { type: 'video', quality: '720p', ext: 'mp4', has_audio: true, url: '/api/platform/stream?q=720' },
        ],
      },
      'https://api.example.com/api/platform/extract',
      'video'
    ),
    'https://api.example.com/api/platform/stream?q=720'
  );
  assert.equal(extractMirrorDownloadUrl({ error: 'nope' }), null);
});

test('detectAudioContentType identifies MP3, M4A, OGG, and WebM magic bytes accurately', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ondine-mime-'));
  try {
    const mp3File = path.join(tmpDir, 'test1.media');
    fs.writeFileSync(mp3File, Buffer.from([0x49, 0x44, 0x33, 0x04, 0x00, 0x00, 0x00, 0x00]));
    assert.equal(detectAudioContentType(mp3File), 'audio/mpeg');

    const m4aFile = path.join(tmpDir, 'test2.media');
    fs.writeFileSync(m4aFile, Buffer.from([0x00, 0x00, 0x00, 0x20, 0x66, 0x74, 0x79, 0x70]));
    assert.equal(detectAudioContentType(m4aFile), 'audio/mp4');

    const oggFile = path.join(tmpDir, 'test3.media');
    fs.writeFileSync(oggFile, Buffer.from('OggS\x00\x02\x00\x00', 'binary'));
    assert.equal(detectAudioContentType(oggFile), 'audio/ogg');

    const webmFile = path.join(tmpDir, 'test4.media');
    fs.writeFileSync(webmFile, Buffer.from([0x1a, 0x45, 0xdf, 0xa3, 0x93, 0x42, 0x86, 0x81]));
    assert.equal(detectAudioContentType(webmFile), 'audio/webm');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('vcStore handles play_next, autoplay, and repeat modes properly', () => {
  upsertBotVcState({
    chatId: '-100999888777',
    groupTitle: 'Test Group',
    currentTrack: {
      vidid: 'track-1',
      title: 'First Song',
      artist: 'Admin',
      duration: 200,
      coverUrl: '',
      requestedBy: 'Admin',
    },
    queue: [
      {
        vidid: 'track-3',
        title: 'Third Song',
        artist: 'Member',
        duration: 180,
        coverUrl: '',
        requestedBy: 'Member',
      },
    ],
    source: 'bot',
  });

  const nextRes = applyVcControlAndEnqueue({
    chatId: '-100999888777',
    action: 'play_next',
    payload: {
      track: {
        vidid: 'track-2',
        title: 'Second Up Next',
        artist: 'Admin',
        duration: 190,
        coverUrl: '',
        requestedBy: 'Admin',
      },
    },
    issuedBy: 'Admin',
  });

  assert.equal(nextRes.session.queue[0]?.vidid, 'track-2');
  assert.equal(nextRes.session.queue[1]?.vidid, 'track-3');

  const repeatRes = applyVcControlAndEnqueue({
    chatId: '-100999888777',
    action: 'repeat',
    payload: { mode: 'one' },
    issuedBy: 'Admin',
  });
  assert.equal(repeatRes.session.repeatMode, 'one');

  const autoRes = applyVcControlAndEnqueue({
    chatId: '-100999888777',
    action: 'autoplay',
    payload: { enabled: false },
    issuedBy: 'Admin',
  });
  assert.equal(autoRes.session.autoplay, false);
});

test('isTrackCachedOnDisk and prefetchMediaTrack handle cache state and invalid ids cleanly', async () => {
  assert.equal(isTrackCachedOnDisk('nonexistent_vidid_xyz'), false);
  const res = await prefetchMediaTrack('   ');
  assert.deepEqual(res, { cached: false, source: 'invalid' });

  // Seed a valid cached media file in /tmp/ondine-audio-cache and verify instant cache hit
  const cacheDir = path.resolve('/tmp/ondine-audio-cache');
  fs.mkdirSync(cacheDir, { recursive: true });
  const testVid = 'test_prefetch_cache_99';
  const cacheFile = path.resolve(cacheDir, `${testVid}.media`);
  const payload = Buffer.concat([Buffer.from([0x49, 0x44, 0x33]), Buffer.alloc(4096, 1)]);
  fs.writeFileSync(cacheFile, payload);
  try {
    assert.equal(isTrackCachedOnDisk(testVid, 'audio'), true);
    const cachedRes = await prefetchMediaTrack(testVid, 'Test Cached Song', 'audio');
    assert.deepEqual(cachedRes, { cached: true, source: 'cache' });
  } finally {
    fs.rmSync(cacheFile, { force: true });
  }
});

test('buildYtdlpAuthArgs uses cookie-compatible tv/web clients when cookies.txt is present', () => {
  const withoutCookie = buildYtdlpAuthArgs(null);
  assert.ok(withoutCookie.includes('youtube:player_client=android,ios,mweb,web'));
  assert.ok(!withoutCookie.includes('--cookies'));

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ondine-cookie-'));
  const cookiePath = path.join(tmpDir, 'cookies.txt');
  fs.writeFileSync(
    cookiePath,
    '# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tfake_session_cookie_value_12345\n'
  );
  const prevEnv = process.env.COOKIES_FILE;
  process.env.COOKIES_FILE = cookiePath;
  try {
    assert.equal(findYoutubeCookiesFile(), cookiePath);
    const withCookie = buildYtdlpAuthArgs();
    assert.ok(withCookie.includes('--cookies'));
    assert.ok(withCookie.includes(cookiePath));
    assert.ok(withCookie.includes('youtube:player_client=tv,web,mweb'));
  } finally {
    if (prevEnv === undefined) delete process.env.COOKIES_FILE;
    else process.env.COOKIES_FILE = prevEnv;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
