import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildEqCurvePath,
  clampEqGain,
  clampSeekSeconds,
  computeEqDspParams,
  filterTracks,
  formatDb,
  formatDuration,
  getActiveLyricIndex,
  getEqPresetBands,
  getNextTrackIndex,
  getPrevTrackIndex,
  MAX_CONSECUTIVE_STREAM_FAILS,
  normalizeTrackTitleKey,
  selectNextAutoplayTrack,
  shouldAutoRecoverStreamError,
  spawnWave,
  stepWaves,
  toggleItemInList,
  validatePlaylistName,
} from './playerLogic';
import type { Track, WaveRipple } from '../types/music';

const sampleTracks: Track[] = [
  {
    id: 't1',
    vidid: 'vid-1',
    title: 'Kesariya (Official Audio)',
    artist: 'Arijit Singh',
    album: 'Brahmastra',
    duration: 215,
    mood: 'Deep Focus',
    coverUrl: '/a.jpg',
    bpm: 92,
    formatLabel: '24-bit · 96 kHz',
    palette: { primary: '#38bdf8', secondary: '#1e3a8a', rippleRgb: '125, 211, 252' },
    waveform: [0.4, 0.8],
    lyrics: [
      { time: 0, text: 'Line one' },
      { time: 18, text: 'Line two' },
      { time: 45, text: 'Line three' },
    ],
  },
  {
    id: 't2',
    vidid: 'vid-2',
    title: 'Kesariya [Lyrics 4K]',
    artist: 'Arijit Singh',
    album: 'Single',
    duration: 215,
    mood: 'Midnight Drive',
    coverUrl: '/b.jpg',
    bpm: 108,
    formatLabel: '24-bit · 48 kHz',
    palette: { primary: '#f59e0b', secondary: '#78350f', rippleRgb: '252, 211, 77' },
    waveform: [0.5, 0.7],
    lyrics: [],
  },
  {
    id: 't3',
    vidid: 'vid-3',
    title: 'Apna Bana Le',
    artist: 'Arijit Singh',
    album: 'Bhediya',
    duration: 204,
    mood: 'Velvet Acoustic',
    coverUrl: '/c.jpg',
    bpm: 96,
    formatLabel: 'Hi-Res',
    palette: { primary: '#5eead4', secondary: '#134e4a', rippleRgb: '134, 239, 222' },
    waveform: [0.4, 0.6],
    lyrics: [],
  },
];

test('formatDuration formats seconds cleanly', () => {
  assert.equal(formatDuration(0), '0:00');
  assert.equal(formatDuration(65), '1:05');
  assert.equal(formatDuration(215), '3:35');
  assert.equal(formatDuration(-4), '0:00');
});

test('clampSeekSeconds constrains seek targets within bounds', () => {
  assert.equal(clampSeekSeconds(-10, 200), 0);
  assert.equal(clampSeekSeconds(95.8, 200), 95);
  assert.equal(clampSeekSeconds(400, 200), 200);
  assert.equal(clampSeekSeconds(Number.NaN, 200), 0);
});

test('normalizeTrackTitleKey and selectNextAutoplayTrack prevent duplicate loops', () => {
  assert.equal(normalizeTrackTitleKey('Kesariya (Official Video) [HD]'), 'kesariya');
  assert.equal(normalizeTrackTitleKey('Kesariya [Lyrics 4K]'), 'kesariya');
  assert.equal(normalizeTrackTitleKey('Kesariya - Slowed & Reverb | Arijit Singh'), 'kesariya');
  assert.equal(normalizeTrackTitleKey('Apna Bana Le Unplugged Cover'), 'apna bana le');

  const next = selectNextAutoplayTrack(sampleTracks, ['vid-1'], ['kesariya']);
  assert.equal(next?.vidid, 'vid-3');

  // Substring after pipe + jukebox compilations must also be skipped
  const withPipeAndJukebox: Track[] = [
    {
      ...sampleTracks[1],
      id: 't-pipe',
      vidid: 'vid-pipe',
      title: 'Hindi Superhit Mix | Kesariya Song Official',
    },
    {
      ...sampleTracks[1],
      id: 't-juke',
      vidid: 'vid-juke',
      title: 'Arijit Singh Best Of 2024 Nonstop Jukebox',
      duration: 2400,
    },
    sampleTracks[2],
  ];
  const filteredNext = selectNextAutoplayTrack(withPipeAndJukebox, ['vid-1'], ['kesariya']);
  assert.equal(filteredNext?.vidid, 'vid-3');

  // When every candidate has already been played, must return null instead of looping back to Song 1
  const exhausted = selectNextAutoplayTrack(
    sampleTracks,
    ['vid-1', 'vid-3'],
    ['kesariya', 'apna bana le']
  );
  assert.equal(exhausted, null);
});

test('filterTracks filters by mood and search query', () => {
  assert.equal(filterTracks(sampleTracks, 'All', '').length, 3);
  assert.equal(filterTracks(sampleTracks, 'Midnight Drive', '').length, 1);
  assert.equal(filterTracks(sampleTracks, 'All', 'bhediya')[0]?.id, 't3');
  assert.equal(filterTracks(sampleTracks, 'Deep Focus', 'bhediya').length, 0);
});

test('getNextTrackIndex handles repeat, end of queue, and deterministic shuffle', () => {
  assert.equal(getNextTrackIndex(0, 3, 'off', false), 1);
  assert.equal(getNextTrackIndex(2, 3, 'off', false), -1);
  assert.equal(getNextTrackIndex(2, 3, 'all', false), 0);
  assert.equal(getNextTrackIndex(1, 3, 'one', false), 1);
  assert.equal(getNextTrackIndex(1, 3, 'off', true, 0.0), 0);
  assert.equal(getNextTrackIndex(1, 3, 'off', true, 0.9), 2);
});

test('getPrevTrackIndex restarts when >3s and goes back when <=3s', () => {
  assert.deepEqual(getPrevTrackIndex(1, 3, 12, 'off'), { index: 1, resetProgress: true });
  assert.deepEqual(getPrevTrackIndex(1, 3, 2, 'off'), { index: 0, resetProgress: true });
  assert.deepEqual(getPrevTrackIndex(0, 3, 1, 'all'), { index: 2, resetProgress: true });
});

test('getActiveLyricIndex tracks playback timestamp accurately', () => {
  const lyrics = sampleTracks[0].lyrics;
  assert.equal(getActiveLyricIndex(lyrics, 0), 0);
  assert.equal(getActiveLyricIndex(lyrics, 20), 1);
  assert.equal(getActiveLyricIndex(lyrics, 60), 2);
  assert.equal(getActiveLyricIndex([], 10), -1);
});

test('toggleItemInList toggles presence without mutating input', () => {
  const original = ['a', 'b'];
  assert.deepEqual(toggleItemInList(original, 'c'), ['a', 'b', 'c']);
  assert.deepEqual(toggleItemInList(original, 'a'), ['b']);
  assert.deepEqual(original, ['a', 'b']);
});

test('validatePlaylistName rejects empty, short, or duplicate names', () => {
  assert.equal(validatePlaylistName('   ', []).valid, false);
  assert.equal(validatePlaylistName('A', []).valid, false);
  assert.equal(validatePlaylistName('Late Night', ['late night']).valid, false);
  assert.deepEqual(validatePlaylistName('  Rainy Glass  ', ['Morning']), {
    valid: true,
    name: 'Rainy Glass',
    error: null,
  });
});

test('spawnWave and stepWaves advance and expire ripples cleanly', () => {
  let waves: WaveRipple[] = [];
  waves = spawnWave(waves, { id: 1, x: 100, y: 200, rgb: '125, 211, 252', duration: 500 });
  assert.equal(waves.length, 1);
  waves = stepWaves(waves, 250);
  assert.equal(waves.length, 1);
  assert.equal(waves[0].age, 250);
  waves = stepWaves(waves, 300);
  assert.equal(waves.length, 0);
});

test('EQ presets, clamping, and curve path generation work accurately', () => {
  assert.deepEqual(getEqPresetBands('Flat'), [0, 0, 0, 0, 0]);
  assert.equal(getEqPresetBands('Bass')[0], 6.5);
  assert.equal(clampEqGain(20), 12);
  assert.equal(clampEqGain(-18), -12);
  assert.equal(clampEqGain(3.4), 3.5);
  assert.equal(formatDb(4.5), '+4.5 dB');
  assert.equal(formatDb(0), '0.0 dB');
  const path = buildEqCurvePath([0, 0, 0, 0, 0], 500, 140);
  assert.equal(path.startsWith('M 24.0 70.0'), true);
  assert.equal(path.includes('C '), true);
});

test('computeEqDspParams computes preamp, sub-bass, spatial curves, and Mid/Side stereo width accurately', () => {
  const neutral = computeEqDspParams(
    { bands: [0, 0, 0, 0, 0], preamp: 0, bassBoost: 0, stereoWidth: 50 },
    'Pure Stereo'
  );
  assert.equal(neutral.preampLinear, 1);
  assert.equal(neutral.subBassGainDb, 0);
  assert.deepEqual(neutral.bandGainsDb, [0, 0, 0, 0, 0]);
  assert.equal(neutral.directGain, 1);
  assert.equal(neutral.crossGain, 0);

  const mono = computeEqDspParams(
    { bands: [6, 0, 0, 0, 0], preamp: 6, bassBoost: 100, stereoWidth: 0 },
    'Warm Analog'
  );
  assert.ok(mono.preampLinear > 1.99 && mono.preampLinear < 2.01);
  assert.equal(mono.subBassGainDb, 10.5);
  assert.equal(mono.bandGainsDb[0], 7.5);
  assert.equal(mono.bandGainsDb[4], -2);
  assert.equal(mono.directGain, 0.5);
  assert.equal(mono.crossGain, 0.5);

  const wideHall = computeEqDspParams(
    { bands: [0, 0, 0, 2, 3], preamp: -6, bassBoost: 50, stereoWidth: 100 },
    'Glass Hall'
  );
  assert.ok(wideHall.preampLinear > 0.5 && wideHall.preampLinear < 0.51);
  assert.equal(wideHall.subBassGainDb, 4);
  assert.equal(wideHall.bandGainsDb[3], 3.5);
  assert.equal(wideHall.bandGainsDb[4], 5.5);
  assert.equal(wideHall.directGain, 1.5);
  assert.equal(wideHall.crossGain, -0.5);
});

test('Autoplay anti-repeat rejects typo-glued alternate audio editions of the same song', () => {
  const seenKey = normalizeTrackTitleKey(
    'DUA (Official Video): Prabhakar Raj | New Hindi Song | T-Series'
  );
  const dupCandidate: Track = {
    ...sampleTracks[0],
    id: 'yt-duaFull001',
    vidid: 'duaFull001',
    title: 'DUA (Full Audio): Prabhakar RajI New Hindi Song IT-Series song',
  };
  const freshCandidate: Track = {
    ...sampleTracks[0],
    id: 'yt-fresh002',
    vidid: 'fresh002',
    title: 'Kesariya (Official Video) | Arijit Singh',
  };

  const picked = selectNextAutoplayTrack(
    [dupCandidate, freshCandidate],
    ['duaOrig000'],
    [seenKey]
  );
  assert.equal(picked?.vidid, 'fresh002');
});

test('shouldAutoRecoverStreamError keeps streaming alive when autoplay or queue has candidates and stops infinite failure loops', () => {
  assert.equal(
    shouldAutoRecoverStreamError({
      isVcMode: false,
      autoplayEnabled: true,
      hasOtherQueuedTrack: false,
      consecutiveFailures: 0,
    }),
    true
  );

  assert.equal(
    shouldAutoRecoverStreamError({
      isVcMode: false,
      autoplayEnabled: false,
      hasOtherQueuedTrack: true,
      consecutiveFailures: 1,
    }),
    true
  );

  assert.equal(
    shouldAutoRecoverStreamError({
      isVcMode: false,
      autoplayEnabled: false,
      hasOtherQueuedTrack: false,
      consecutiveFailures: 0,
    }),
    false
  );

  assert.equal(
    shouldAutoRecoverStreamError({
      isVcMode: true,
      autoplayEnabled: true,
      hasOtherQueuedTrack: true,
      consecutiveFailures: 0,
    }),
    false
  );

  assert.equal(
    shouldAutoRecoverStreamError({
      isVcMode: false,
      autoplayEnabled: true,
      hasOtherQueuedTrack: true,
      consecutiveFailures: MAX_CONSECUTIVE_STREAM_FAILS,
    }),
    false
  );
});
