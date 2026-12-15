import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildLyricsSearchQueries,
  cleanTrackMetaForLyrics,
  parseSyncedLrc,
  selectBestLrclibCandidate,
} from './lyricsService';

test('cleanTrackMetaForLyrics strips YouTube video noise and extracts clean song & artist', () => {
  const res = cleanTrackMetaForLyrics(
    'Kesariya (Official Video) | Brahmastra | Ranbir Kapoor, Alia Bhatt | Pritam',
    'Sony Music India'
  );
  assert.equal(res.trackName, 'Kesariya');
  assert.equal(res.artistName, '');
  assert.ok(res.pipeArtistHints.includes('Pritam'));

  const dashRes = cleanTrackMetaForLyrics(
    'Arijit Singh - Tum Hi Ho (Full Song) [HD 4K]',
    'Requested by Ritesh'
  );
  assert.equal(dashRes.artistName, 'Arijit Singh');
  assert.equal(dashRes.trackName, 'Tum Hi Ho');

  const topicRes = cleanTrackMetaForLyrics('Blinding Lights (Official Audio)', 'The Weeknd - Topic');
  assert.equal(topicRes.trackName, 'Blinding Lights');
  assert.equal(topicRes.artistName, 'The Weeknd');
});

test('cleanTrackMetaForLyrics + buildLyricsSearchQueries handles Bollywood Song-Movie dash & quoted titles', () => {
  const bolly = cleanTrackMetaForLyrics(
    'Kesariya - Brahmāstra | Ranbir Kapoor | Alia Bhatt | Pritam | Arijit Singh',
    'Sony Music India'
  );
  assert.ok(bolly.alternateTrackNames.includes('Kesariya'));
  assert.ok(bolly.pipeArtistHints.includes('Arijit Singh'));
  const queries = buildLyricsSearchQueries(bolly);
  assert.ok(
    queries.some((q) => q.toLowerCase().includes('kesariya') && q.toLowerCase().includes('arijit'))
  );

  const quoted = cleanTrackMetaForLyrics(
    '"Tum Hi Ho" Aashiqui 2 Full Song With Lyrics | Aditya Roy Kapur',
    'T-Series'
  );
  assert.equal(quoted.trackName, 'Tum Hi Ho');
});

test('parseSyncedLrc parses standard, millisecond, and multi-timestamp LRC lines chronologically', () => {
  const lrc = `
[ti:Kesariya]
[00:12.50] Mujhko itna bataye koi
[00:18.250][01:02.10] Kesariya tera ishq hai piya
[00:25.00]
[00:26.4] Rang jaaun jo main haath lagaaun
`;
  const lines = parseSyncedLrc(lrc);
  assert.equal(lines.length, 4);
  assert.deepEqual(lines[0], { time: 12.5, text: 'Mujhko itna bataye koi' });
  assert.deepEqual(lines[1], { time: 18.25, text: 'Kesariya tera ishq hai piya' });
  assert.deepEqual(lines[2], { time: 26.4, text: 'Rang jaaun jo main haath lagaaun' });
  assert.deepEqual(lines[3], { time: 62.1, text: 'Kesariya tera ishq hai piya' });
});

test('selectBestLrclibCandidate prefers synced lyrics matching title, alternate title, and duration', () => {
  const best = selectBestLrclibCandidate(
    [
      {
        trackName: 'Kesariya',
        artistName: 'Arijit Singh',
        duration: 268,
        plainLyrics: 'Plain lyrics only text that is long enough to be considered valid.',
        syncedLyrics: null,
      },
      {
        trackName: 'Kesariya',
        artistName: 'Arijit Singh',
        duration: 269,
        syncedLyrics:
          '[00:10.00] Line one\n[00:15.00] Line two\n[00:20.00] Line three\n[00:25.00] Line four',
      },
      {
        trackName: 'Kesariya Remix',
        artistName: 'DJ Random',
        duration: 140,
        syncedLyrics: '[00:10.00] One\n[00:15.00] Two\n[00:20.00] Three',
      },
    ],
    'Brahmastra',
    'Kesariya',
    268,
    ['Kesariya'],
    ['Arijit Singh']
  );

  assert.equal(best?.trackName, 'Kesariya');
  assert.equal(best?.duration, 269);
  assert.ok(best?.syncedLyrics);
});
