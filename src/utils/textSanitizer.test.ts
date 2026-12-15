import test from 'node:test';
import assert from 'node:assert/strict';
import { decodeHtmlEntities, sanitizeDisplayText } from './textSanitizer';

test('decodeHtmlEntities decodes named and numeric entities cleanly', () => {
  assert.equal(decodeHtmlEntities('Tom &amp; Jerry &#39;Live&#39; &quot;HD&quot;'), 'Tom & Jerry \'Live\' "HD"');
  assert.equal(decodeHtmlEntities('Arijit &#x2014; Tum Hi Ho'), 'Arijit — Tum Hi Ho');
});

test('sanitizeDisplayText strips PUA, replacement chars, lone surrogates, and control chars', () => {
  const broken = `Kesariya \uE001\uF8FF \uFFFD \uD800 Live\u0007`;
  assert.equal(sanitizeDisplayText(broken), 'Kesariya Live');
  assert.equal(sanitizeDisplayText('\uE005\uFFFD', 'Unknown Track'), 'Unknown Track');
});

test('sanitizeDisplayText normalizes fancy Telegram fonts without breaking Indic scripts or emojis', () => {
  assert.equal(sanitizeDisplayText('𝐋𝐚𝐤𝐬𝐡𝐦𝐚𝐧'), 'Lakshman');
  assert.equal(sanitizeDisplayText('𝓡𝓸𝓱𝓲𝓽'), 'Rohit');
  assert.equal(sanitizeDisplayText('ꪖꪜꪱ'), 'avi');
  assert.equal(sanitizeDisplayText('꧁ᎪᏴᏟ꧂'), 'ABC');
  assert.equal(sanitizeDisplayText('ᗩᗷᑕ'), 'ABC');
  assert.equal(sanitizeDisplayText('राहुल शर्मा 🎵'), 'राहुल शर्मा 🎵');
  assert.equal(sanitizeDisplayText('সৌরভ দাস'), 'সৌরভ দাস');
});

test('sanitizeDisplayText strips leaked HTML tags and collapses whitespace', () => {
  assert.equal(sanitizeDisplayText('<b>Arijit   &amp;  Shreya</b>'), 'Arijit & Shreya');
});
