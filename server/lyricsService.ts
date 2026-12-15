import { raceFetchLyrics } from './musicRacer';

export interface SyncedLyricLine {
  time: number;
  text: string;
}

export interface LyricsLookupResult {
  synced: boolean;
  lines: SyncedLyricLine[];
  plainLyrics: string | null;
  lyrics: string | null;
  source: 'lrclib' | 'lyrics_ovh' | 'mirror' | 'none';
  matchedTitle?: string;
  matchedArtist?: string;
}

interface LrclibTrackRecord {
  id?: number;
  trackName?: string;
  artistName?: string;
  albumName?: string;
  duration?: number;
  instrumental?: boolean;
  plainLyrics?: string | null;
  syncedLyrics?: string | null;
}

const NOISE_BRACKET_RE =
  /(\(|\[|\{)[^()[\]{}]*(official|video|audio|lyric|lyrical|full\s*song|full\s*video|hd|4k|8k|uhd|visualizer|music\s*video|mv|slowed|reverb|lofi|lo-fi|remix|mashup|status|ringtone|karaoke|unplugged|live|cover|explicit|clean|prod\.|feat\.|ft\.|starring|from\s+["']|hindi|punjabi|tamil|telugu|malayalam|kannada|bengali|bhojpuri|english|version|extended|original|soundtrack|ost|bonus|remastered|animated|8d|bass\s*boosted)[^()[\]{}]*(\)|\]|\})/gi;

const BARE_NOISE_RE =
  /\b(official\s*music\s*video|official\s*video|official\s*audio|official\s*lyric\s*video|lyric\s*video|lyrical\s*video|lyrical\s*song|full\s*video\s*song|full\s*audio\s*song|full\s*song|full\s*video|full\s*audio|with\s*lyrics|video\s*song|audio\s*song|hindi\s*song|punjabi\s*song|new\s*song|latest\s*song|trending\s*song|slowed\s*\+?\s*reverb|slowed\s*and\s*reverb|lofi\s*remix|lo-fi\s*remix|whatsapp\s*status|4k\s*video|hd\s*video|8d\s*audio|bass\s*boosted|lyrical|lyrics|unplugged|karaoke|ringtone)\b/gi;

const TRAILING_PIPE_RE = /\s*[|｜•]\s*.*$/;
const CHANNEL_NOISE_RE =
  /\b(t-series|t\s*series|sony\s*music\s*india|sony\s*music\s*south|zee\s*music\s*company|zee\s*music|yrf|saregama\s*music|saregama|tips\s*official|tips\s*music|speed\s*records|desi\s*music\s*factory|white\s*hill\s*music|times\s*music|panoramic\s*music|eros\s*now|dharma\s*productions|vevo|coke\s*studio|mtv\s*unplugged|youtube\s*audio)\b/gi;
const ARTIST_SUFFIX_RE = /\s*-\s*topic$/i;
const REQUESTED_BY_RE = /^requested\s+by\b/i;
const FEAT_TAIL_RE = /\s+\b(ft\.?|feat\.?|featuring)\b\s+.*$/i;

function stripQuotesAndEdges(text: string): string {
  return text
    .replace(/[\u200B-\u200D\uFEFF]/g, '')
    .replace(/["""'''`]+/g, ' ')
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[-–—:·,|/\\\s]+|[-–—:·,|/\\\s]+$/g, '')
    .trim();
}

function cleanSingleSegment(raw: string): string {
  return stripQuotesAndEdges(
    (raw || '')
      .replace(NOISE_BRACKET_RE, ' ')
      .replace(CHANNEL_NOISE_RE, ' ')
      .replace(BARE_NOISE_RE, ' ')
      .replace(/\s*\([^)]*$/g, '')
      .replace(/\s*\[[^\]]*$/g, '')
  );
}

/**
 * Extracts likely singer/composer names from pipe-separated YouTube titles
 * e.g. "Kesariya - Brahmāstra | Ranbir Kapoor | Alia Bhatt | Pritam | Arijit Singh" -> ["Arijit Singh", "Pritam"]
 */
function extractPipeHints(rawTitle: string): string[] {
  const parts = (rawTitle || '')
    .split(/[|｜•]/)
    .map((p) => cleanSingleSegment(p))
    .filter((p) => p.length >= 2 && p.length <= 42);
  if (parts.length <= 1) return [];

  // Typically the final 1-2 pipe segments contain singer/composer credits
  const tail = parts.slice(1).reverse();
  const hints: string[] = [];
  for (const seg of tail) {
    const subParts = seg
      .split(/[,&]/)
      .map((s) => stripQuotesAndEdges(s))
      .filter((s) => s.length >= 3 && s.length <= 32 && !/^\d+$/.test(s));
    for (const sp of subParts) {
      if (!hints.includes(sp)) hints.push(sp);
      if (hints.length >= 3) return hints;
    }
  }
  return hints;
}

export interface CleanedLyricsMeta {
  trackName: string;
  artistName: string;
  searchQuery: string;
  alternateTrackNames: string[];
  pipeArtistHints: string[];
}

export function cleanTrackMetaForLyrics(
  rawTitle: string,
  rawArtist?: string
): CleanedLyricsMeta {
  const pipeArtistHints = extractPipeHints(rawTitle);

  // Extract quoted song title if the YouTube title leads with quotes like: "Tum Hi Ho" Aashiqui 2 Full Song
  const leadingQuoteMatch = /^\s*["“'‘]([^"”'’]{2,60})["”'’]/.exec(rawTitle || '');
  const quotedTitle = leadingQuoteMatch ? cleanSingleSegment(leadingQuoteMatch[1]) : '';

  const beforePipe = (rawTitle || '').replace(TRAILING_PIPE_RE, '');
  let title = cleanSingleSegment(beforePipe);

  let artist = cleanSingleSegment((rawArtist || '').replace(ARTIST_SUFFIX_RE, ''));
  if (
    REQUESTED_BY_RE.test(artist) ||
    /^youtube/i.test(artist) ||
    /^unknown/i.test(artist) ||
    /^ondine/i.test(artist) ||
    /^group\s/i.test(artist) ||
    /^member$/i.test(artist)
  ) {
    artist = '';
  }

  const alternateTrackNames: string[] = [];
  if (quotedTitle && quotedTitle.length >= 2) {
    alternateTrackNames.push(quotedTitle);
  }

  // Handle "A - B" titles carefully (can be "Artist - Song" OR "Song - Movie")
  const dashMatch = /^(.+?)\s+[-–—:]\s+(.+)$/.exec(title);
  if (dashMatch) {
    const left = stripQuotesAndEdges(dashMatch[1].replace(FEAT_TAIL_RE, ''));
    const right = stripQuotesAndEdges(dashMatch[2].replace(FEAT_TAIL_RE, ''));

    if (!artist && left.length >= 2 && right.length >= 2) {
      if (/^(from|movie|film|ost|season|album)\b/i.test(right)) {
        title = left;
      } else {
        // Keep BOTH halves as candidates!
        // Standard western/YouTube format: "Artist - Song" -> artist=left, title=right,
        // while Bollywood format: "Kesariya - Brahmāstra" -> left is actually the song!
        artist = left;
        title = right;
        if (!alternateTrackNames.includes(left)) {
          alternateTrackNames.push(left);
        }
      }
    } else if (artist && left.toLowerCase().includes(artist.toLowerCase()) && right.length >= 2) {
      title = right;
    } else if (artist && right.toLowerCase().includes(artist.toLowerCase()) && left.length >= 2) {
      title = left;
    } else if (right.length >= 2 && /^(full\s*song|official|lyric|video|audio)/i.test(right)) {
      title = left;
    } else if (left.length >= 2) {
      if (!alternateTrackNames.includes(left)) alternateTrackNames.push(left);
      if (right.length >= 2 && !alternateTrackNames.includes(right)) {
        alternateTrackNames.push(right);
      }
    }
  }

  // Remove trailing "ft. ..." from final title while keeping a stripped alternate
  const noFeatTitle = stripQuotesAndEdges(title.replace(FEAT_TAIL_RE, ''));
  if (noFeatTitle && noFeatTitle !== title) {
    if (!alternateTrackNames.includes(noFeatTitle)) alternateTrackNames.push(noFeatTitle);
    title = noFeatTitle;
  }

  // If quoted title exists and current title has extra movie/album words appended, prefer quotedTitle as primary alternate
  if (quotedTitle && title.toLowerCase().startsWith(quotedTitle.toLowerCase()) && title.length > quotedTitle.length + 2) {
    if (!alternateTrackNames.includes(title)) alternateTrackNames.push(title);
    title = quotedTitle;
  }

  title = stripQuotesAndEdges(title);
  artist = stripQuotesAndEdges(artist.replace(FEAT_TAIL_RE, ''));

  const fallbackTitle = stripQuotesAndEdges(rawTitle || '');
  const finalTitle = title || quotedTitle || fallbackTitle;
  const searchQuery = artist ? `${finalTitle} ${artist}`.trim() : finalTitle;

  return {
    trackName: finalTitle,
    artistName: artist,
    searchQuery,
    alternateTrackNames: alternateTrackNames.filter(
      (alt) => alt.length >= 2 && alt.toLowerCase() !== finalTitle.toLowerCase()
    ),
    pipeArtistHints,
  };
}

export function buildLyricsSearchQueries(meta: CleanedLyricsMeta): string[] {
  const ordered: string[] = [];
  const pushUnique = (q: string) => {
    const clean = stripQuotesAndEdges(q);
    if (clean.length < 2) return;
    if (!ordered.some((existing) => existing.toLowerCase() === clean.toLowerCase())) {
      ordered.push(clean);
    }
  };

  // 1. Primary track + artist
  if (meta.artistName) {
    pushUnique(`${meta.trackName} ${meta.artistName}`);
  }

  // 2. Alternate track name + pipe-extracted singer hint (fixes "Kesariya - Brahmāstra | ... | Arijit Singh"!)
  for (const alt of meta.alternateTrackNames) {
    if (meta.pipeArtistHints[0]) {
      pushUnique(`${alt} ${meta.pipeArtistHints[0]}`);
    }
    pushUnique(alt);
  }

  // 3. Primary track + pipe-extracted singer hint (fixes "Chaleya (Hindi) | Jawan | Arijit S"!)
  if (meta.pipeArtistHints[0]) {
    pushUnique(`${meta.trackName} ${meta.pipeArtistHints[0]}`);
  }

  // 4. Primary track alone
  pushUnique(meta.trackName);

  // 5. Compact core words (first 3-4 meaningful words) for long YouTube titles
  const words = meta.trackName.split(/\s+/).filter((w) => w.length >= 2);
  if (words.length > 4) {
    pushUnique(words.slice(0, 4).join(' '));
  }

  return ordered.slice(0, 6);
}

const LRC_TIMESTAMP_RE = /\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]/g;

export function parseSyncedLrc(lrcText?: string | null): SyncedLyricLine[] {
  if (!lrcText || typeof lrcText !== 'string') return [];

  const parsed: SyncedLyricLine[] = [];
  const rawLines = lrcText.split(/\r?\n/);

  for (const rawLine of rawLines) {
    const timestamps: number[] = [];
    let match: RegExpExecArray | null;
    LRC_TIMESTAMP_RE.lastIndex = 0;

    while ((match = LRC_TIMESTAMP_RE.exec(rawLine)) !== null) {
      const mins = Number(match[1]);
      const secs = Number(match[2]);
      const fracRaw = match[3] || '0';
      const frac =
        fracRaw.length === 1
          ? Number(fracRaw) / 10
          : fracRaw.length === 2
            ? Number(fracRaw) / 100
            : Number(fracRaw) / 1000;
      if (Number.isFinite(mins) && Number.isFinite(secs) && Number.isFinite(frac)) {
        timestamps.push(Math.round((mins * 60 + secs + frac) * 100) / 100);
      }
    }

    if (timestamps.length === 0) continue;

    const text = rawLine.replace(LRC_TIMESTAMP_RE, '').trim();
    if (!text) continue;

    for (const time of timestamps) {
      parsed.push({ time, text });
    }
  }

  parsed.sort((a, b) => a.time - b.time);

  const deduped: SyncedLyricLine[] = [];
  for (const item of parsed) {
    const prev = deduped[deduped.length - 1];
    if (prev && Math.abs(prev.time - item.time) < 0.05 && prev.text === item.text) {
      continue;
    }
    deduped.push(item);
  }
  return deduped;
}

function normalizeMatchTokens(text: string): Set<string> {
  return new Set(
    (text || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9\s]/g, ' ')
      .split(/\s+/)
      .filter((t) => t.length >= 2)
  );
}

function tokenOverlapScore(a: string, b: string): number {
  const ta = normalizeMatchTokens(a);
  const tb = normalizeMatchTokens(b);
  if (ta.size === 0 || tb.size === 0) return 0;
  let hits = 0;
  for (const tok of ta) {
    if (tb.has(tok)) hits += 1;
  }
  return hits / Math.max(ta.size, tb.size);
}

export function selectBestLrclibCandidate(
  candidates: LrclibTrackRecord[],
  targetTitle: string,
  targetArtist = '',
  targetDurationSec = 0,
  alternateTitles: string[] = [],
  artistHints: string[] = []
): LrclibTrackRecord | null {
  if (!Array.isArray(candidates) || candidates.length === 0) return null;

  const titleTargets = [targetTitle, ...alternateTitles].filter(Boolean);
  const artistTargets = [targetArtist, ...artistHints].filter(Boolean);

  let best: LrclibTrackRecord | null = null;
  let bestScore = -1;

  for (const item of candidates) {
    const hasSynced = Boolean(item.syncedLyrics && parseSyncedLrc(item.syncedLyrics).length >= 3);
    const hasPlain = Boolean(item.plainLyrics && item.plainLyrics.trim().length > 20);
    if (!hasSynced && !hasPlain) continue;

    let bestTitleOverlap = 0;
    for (const tt of titleTargets) {
      bestTitleOverlap = Math.max(bestTitleOverlap, tokenOverlapScore(tt, item.trackName || ''));
    }

    let bestArtistOverlap = 0;
    for (const at of artistTargets) {
      bestArtistOverlap = Math.max(bestArtistOverlap, tokenOverlapScore(at, item.artistName || ''));
    }

    // Reject totally unrelated songs if neither title nor artist shares tokens
    if (bestTitleOverlap === 0 && bestArtistOverlap === 0) continue;

    let score = hasSynced ? 100 : 42;
    score += bestTitleOverlap * 55;
    score += bestArtistOverlap * 28;

    // Bonus for non-remix / non-karaoke studio matches when user didn't ask for remix
    const candidateLower = (item.trackName || '').toLowerCase();
    const wantsRemix = /\b(remix|lofi|lo-fi|slowed|karaoke|instrumental|cover)\b/i.test(targetTitle);
    if (!wantsRemix && /\b(remix|karaoke|instrumental|lofi|lo-fi|slowed)\b/i.test(candidateLower)) {
      score -= 16;
    }

    if (targetDurationSec > 10 && typeof item.duration === 'number' && item.duration > 10) {
      const diff = Math.abs(item.duration - targetDurationSec);
      if (diff <= 5) score += 28;
      else if (diff <= 12) score += 18;
      else if (diff <= 25) score += 8;
      else if (diff > 75) score -= 18;
    }

    if (score > bestScore) {
      bestScore = score;
      best = item;
    }
  }

  return best;
}

interface CacheEntry {
  expiresAt: number;
  result: LyricsLookupResult;
}

const LYRICS_CACHE = new Map<string, CacheEntry>();
const LYRICS_CACHE_TTL_MS = 30 * 60_000;
const LYRICS_MISS_TTL_MS = 45_000; // Short negative cache so transient upstream errors recover quickly
const LYRICS_CACHE_MAX = 400;

function readCache(key: string): LyricsLookupResult | null {
  const entry = LYRICS_CACHE.get(key);
  if (!entry) return null;
  if (Date.now() > entry.expiresAt) {
    LYRICS_CACHE.delete(key);
    return null;
  }
  return entry.result;
}

function writeCache(key: string, result: LyricsLookupResult): void {
  if (LYRICS_CACHE.size >= LYRICS_CACHE_MAX) {
    const oldestKey = LYRICS_CACHE.keys().next().value;
    if (oldestKey) LYRICS_CACHE.delete(oldestKey);
  }
  const ttl = result.source === 'none' ? LYRICS_MISS_TTL_MS : LYRICS_CACHE_TTL_MS;
  LYRICS_CACHE.set(key, {
    expiresAt: Date.now() + ttl,
    result,
  });
}

async function fetchJsonSafe<T>(url: string, timeoutMs = 4500): Promise<T | null> {
  try {
    const resp = await fetch(url, {
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        Accept: 'application/json',
        'User-Agent': 'OndineMusicMiniApp/2.0 (https://lrclib.net)',
      },
    });
    if (!resp.ok) return null;
    return (await resp.json()) as T;
  } catch {
    return null;
  }
}

function toResultFromLrclib(record: LrclibTrackRecord): LyricsLookupResult | null {
  const lines = parseSyncedLrc(record.syncedLyrics);
  const plain = (record.plainLyrics || '').trim() || null;
  if (lines.length >= 3) {
    return {
      synced: true,
      lines,
      plainLyrics: plain || lines.map((l) => l.text).join('\n'),
      lyrics: plain || lines.map((l) => l.text).join('\n'),
      source: 'lrclib',
      matchedTitle: record.trackName || undefined,
      matchedArtist: record.artistName || undefined,
    };
  }
  if (plain) {
    return {
      synced: false,
      lines: [],
      plainLyrics: plain,
      lyrics: plain,
      source: 'lrclib',
      matchedTitle: record.trackName || undefined,
      matchedArtist: record.artistName || undefined,
    };
  }
  return null;
}

async function searchLrclibCandidates(query: string, trackNameOnly?: string): Promise<LrclibTrackRecord[]> {
  const url = new URL('https://lrclib.net/api/search');
  if (trackNameOnly) {
    url.searchParams.set('track_name', trackNameOnly);
  } else {
    url.searchParams.set('q', query);
  }
  const list = await fetchJsonSafe<LrclibTrackRecord[]>(url.toString(), 4800);
  return Array.isArray(list) ? list : [];
}

async function fetchLyricsOvh(artist: string, title: string): Promise<string | null> {
  const cleanArtist = stripQuotesAndEdges(artist);
  const cleanTitle = stripQuotesAndEdges(title);
  if (!cleanArtist || !cleanTitle) return null;
  const url = `https://api.lyrics.ovh/v1/${encodeURIComponent(cleanArtist)}/${encodeURIComponent(cleanTitle)}`;
  const data = await fetchJsonSafe<{ lyrics?: string }>(url, 3800);
  const text = (data?.lyrics || '').trim();
  return text.length > 25 ? text : null;
}

export async function fetchSyncedLyrics(params: {
  title: string;
  artist?: string;
  duration?: number;
}): Promise<LyricsLookupResult> {
  const cleaned = cleanTrackMetaForLyrics(params.title, params.artist);
  const durationSec =
    typeof params.duration === 'number' && Number.isFinite(params.duration) && params.duration > 0
      ? Math.round(params.duration)
      : 0;

  if (!cleaned.trackName) {
    return { synced: false, lines: [], plainLyrics: null, lyrics: null, source: 'none' };
  }

  const cacheKey = `${cleaned.trackName.toLowerCase()}|${cleaned.artistName.toLowerCase()}|${cleaned.alternateTrackNames[0]?.toLowerCase() || ''}|${Math.round(durationSec / 10)}`;
  const cached = readCache(cacheKey);
  if (cached) return cached;

  let resolved: LyricsLookupResult | null = null;

  // 1. Fast exact lookup on LRCLIB when artist is known
  if (cleaned.artistName) {
    const exactUrl = new URL('https://lrclib.net/api/get');
    exactUrl.searchParams.set('track_name', cleaned.trackName);
    exactUrl.searchParams.set('artist_name', cleaned.artistName);
    if (durationSec > 10) {
      exactUrl.searchParams.set('duration', String(durationSec));
    }
    const exactRecord = await fetchJsonSafe<LrclibTrackRecord>(exactUrl.toString(), 3500);
    if (exactRecord) {
      const candidate = toResultFromLrclib(exactRecord);
      if (candidate) resolved = candidate;
    }
  }

  // 2. Parallel multi-query fuzzy search on LRCLIB (catches Bollywood/Punjabi pipe titles,
  //    "Song - Movie" swaps, quoted titles, and missing/channel artists!)
  if (!resolved || !resolved.synced) {
    const queries = buildLyricsSearchQueries(cleaned);
    const searchPromises: Promise<LrclibTrackRecord[]>[] = queries
      .slice(0, 4)
      .map((q) => searchLrclibCandidates(q));

    // Also query track_name directly for the primary & first alternate title
    searchPromises.push(searchLrclibCandidates('', cleaned.trackName));
    if (cleaned.alternateTrackNames[0]) {
      searchPromises.push(searchLrclibCandidates('', cleaned.alternateTrackNames[0]));
    }

    const settled = await Promise.allSettled(searchPromises);
    const combined: LrclibTrackRecord[] = [];
    const seenIds = new Set<string>();

    for (const outcome of settled) {
      if (outcome.status !== 'fulfilled') continue;
      for (const rec of outcome.value) {
        const key = rec.id ? String(rec.id) : `${rec.trackName}|${rec.artistName}|${rec.duration}`;
        if (!seenIds.has(key)) {
          seenIds.add(key);
          combined.push(rec);
        }
      }
    }

    const best = selectBestLrclibCandidate(
      combined,
      cleaned.trackName,
      cleaned.artistName,
      durationSec,
      cleaned.alternateTrackNames,
      cleaned.pipeArtistHints
    );
    if (best) {
      const mapped = toResultFromLrclib(best);
      if (mapped && (mapped.synced || !resolved)) {
        resolved = mapped;
      }
    }
  }

  // 3. Fallback to Lyrics.ovh (great coverage for English & popular Bollywood plain lyrics)
  if (!resolved) {
    const pairs: Array<[string, string]> = [];
    if (cleaned.artistName) pairs.push([cleaned.artistName, cleaned.trackName]);
    if (cleaned.pipeArtistHints[0]) {
      pairs.push([cleaned.pipeArtistHints[0], cleaned.alternateTrackNames[0] || cleaned.trackName]);
      if (cleaned.alternateTrackNames[0]) {
        pairs.push([cleaned.pipeArtistHints[0], cleaned.trackName]);
      }
    }
    for (const [a, t] of pairs.slice(0, 2)) {
      const ovhText = await fetchLyricsOvh(a, t);
      if (ovhText) {
        resolved = {
          synced: false,
          lines: [],
          plainLyrics: ovhText,
          lyrics: ovhText,
          source: 'lyrics_ovh',
          matchedTitle: t,
          matchedArtist: a,
        };
        break;
      }
    }
  }

  // 4. Mirror plain-lyrics fallback across clean queries
  if (!resolved) {
    const fallbackQueries = Array.from(
      new Set([
        cleaned.searchQuery,
        cleaned.alternateTrackNames[0] || '',
        cleaned.trackName,
      ].filter((q) => q.length >= 2))
    );
    for (const fq of fallbackQueries.slice(0, 2)) {
      const fallbackText = await raceFetchLyrics(fq);
      if (fallbackText) {
        resolved = {
          synced: false,
          lines: [],
          plainLyrics: fallbackText,
          lyrics: fallbackText,
          source: 'mirror',
        };
        break;
      }
    }
  }

  const finalResult: LyricsLookupResult = resolved || {
    synced: false,
    lines: [],
    plainLyrics: null,
    lyrics: null,
    source: 'none',
  };

  writeCache(cacheKey, finalResult);
  return finalResult;
}
