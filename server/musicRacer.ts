import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';
import type { Request, Response } from 'express';
import { buildSafeTrackSlug, getConfiguredApiUrl, isAllowedExternalBaseUrl } from './telegramAuth';

const execFileAsync = promisify(execFile);

const CACHE_DIR = path.resolve('/tmp/ondine-audio-cache');
fs.mkdirSync(CACHE_DIR, { recursive: true });

export interface RemoteSearchTrack {
  id: string;
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  sourceMirror: string;
  streamUrl: string;
}

export interface HomeSectionData {
  id: string;
  title: string;
  subtitle: string;
  tracks: RemoteSearchTrack[];
}

const HOME_CATEGORIES: Array<{
  id: string;
  title: string;
  subtitle: string;
  queries: string[];
}> = [
  {
    id: 'recent-hits',
    title: 'New Releases (2025–2026)',
    subtitle: 'Fresh chart-toppers and latest studio releases',
    queries: [
      'latest hindi songs 2025 2026 official audio',
      'new bollywood releases 2025 2026 full song audio',
      'latest punjabi songs 2025 2026 official audio',
      'new hindi pop singles 2025 2026 official',
      'fresh bollywood movie songs 2025 2026 audio',
      'new trending indian songs 2025 2026 official',
    ],
  },
  {
    id: 'love-romance',
    title: 'Love & Romance',
    subtitle: 'Heartfelt romantic melodies and timeless love songs',
    queries: [
      'arijit singh shreya ghoshal romantic love song audio',
      'best hindi love songs romantic official audio',
      'vishal mishra jublin nautiyal romantic hindi song',
      'atif aslam evergreen bollywood love song audio',
      'soulful romantic hindi duet songs official',
      'new romantic bollywood love track official audio',
    ],
  },
  {
    id: 'trending',
    title: 'Trending Now',
    subtitle: 'Viral singles and popular tracks streaming right now',
    queries: [
      't-series new hindi songs official audio',
      'hindi pop viral single track official',
      'top trending bollywood hit singles audio',
      'viral instagram reels hindi songs official audio',
      'indian top charts popular songs official',
      'hit hindi single track 2025 official audio',
    ],
  },
  {
    id: 'bollywood-lofi',
    title: 'Bollywood Chill & Lo-Fi',
    subtitle: 'Soulful acoustic, unplugged & late-night chill tracks',
    queries: [
      'indie hindi acoustic songs anuv jain prateek kuhad',
      'soulful hindi lofi romantic songs audio',
      'hindi indie chill songs abdul hannan kaavish',
      'unplugged bollywood romantic audio tracks',
      'calm acoustic hindi melodies official song',
      'late night hindi chill indie official audio',
    ],
  },
  {
    id: 'punjabi-drive',
    title: 'Midnight Drive & Punjabi',
    subtitle: 'Punjabi & hip-hop high-bitrate night cruise tracks',
    queries: [
      'latest punjabi hits diljit dosanjh karan aujla',
      'ap dhillon shubh punjabi bass songs audio',
      'punjabi midnight car drive songs official',
      'top punjabi pop hip hop singles audio',
      'new punjabi romantic beat songs official',
      'trending desi hip hop punjabi tracks',
    ],
  },
  {
    id: 'party-energy',
    title: 'Party & Dance Floor',
    subtitle: 'Upbeat club anthems and weekend dance tracks',
    queries: [
      'bollywood party dance songs badshah honey singh audio',
      'punjabi party club bangers official audio',
      'high energy bollywood dance floor songs official',
      'weekend party hindi dance hits official audio',
      'desi hip hop club workout bangers audio',
      'top bollywood upbeat dance singles official',
    ],
  },
  {
    id: 'global-hits',
    title: 'Global Top Hits',
    subtitle: 'International pop & electronic chart favorites',
    queries: [
      'global top 50 pop hits official audio',
      'the weeknd dua lipa billie eilish top songs',
      'sabrina carpenter bruno mars english pop audio',
      'synthwave pop night drive english hits',
      'international chart toppers official song',
      'chill electronic pop singles 2025 audio',
    ],
  },
];

let homeCache: { sections: HomeSectionData[]; fetchedAt: number } | null = null;
let homeInFlight: Promise<HomeSectionData[]> | null = null;
let homeRefreshCursor = 0;
const HOME_CACHE_TTL_MS = 2 * 60 * 1000;

export function pickHomeCategoryQuery(categoryIndex: number, cursor: number): string {
  const cat = HOME_CATEGORIES[Math.abs(categoryIndex) % HOME_CATEGORIES.length];
  const idx = (Math.abs(cursor) + Math.abs(categoryIndex)) % cat.queries.length;
  return cat.queries[idx];
}

function shuffleTracks<T>(items: T[]): T[] {
  const arr = [...items];
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

function getMusicApiKey(): string {
  return process.env.API_KEY?.trim() || '';
}

function getSingleApiUrl(): string {
  return getConfiguredApiUrl(process.env.API_URL);
}

export function extractYoutubeId(rawInput: string): string | null {
  const input = (rawInput || '').trim();
  if (!input) return null;
  if (/^[A-Za-z0-9_-]{11}$/.test(input)) return input;

  try {
    const withProto = /^https?:\/\//i.test(input) ? input : `https://${input}`;
    const u = new URL(withProto);
    const host = u.hostname.toLowerCase();
    if (
      host.includes('youtube.com') ||
      host.includes('youtube-nocookie.com') ||
      host === 'youtu.be' ||
      host === 'www.youtu.be'
    ) {
      const vParam = u.searchParams.get('v');
      if (vParam && /^[A-Za-z0-9_-]{11}/.test(vParam)) {
        return vParam.slice(0, 11);
      }
      const parts = u.pathname.split('/').filter(Boolean);
      if (host.includes('youtu.be') && parts[0] && /^[A-Za-z0-9_-]{11}/.test(parts[0])) {
        return parts[0].slice(0, 11);
      }
      if (parts.length >= 2 && ['shorts', 'live', 'embed', 'v'].includes(parts[0])) {
        if (/^[A-Za-z0-9_-]{11}/.test(parts[1])) {
          return parts[1].slice(0, 11);
        }
      }
    }
  } catch {
    // Fallback regex below
  }

  const m = /(?:[?&]v=|youtu\.be\/|youtube\.com\/(?:shorts|live|embed|v)\/)([A-Za-z0-9_-]{11})/.exec(
    input
  );
  return m ? m[1] : null;
}

export function canonicalizeQuery(rawInput: string): string {
  const trimmed = rawInput.trim();
  if (!/^https?:\/\//i.test(trimmed)) return trimmed;
  const vidid = extractYoutubeId(trimmed);
  if (vidid && !/[?&]list=/i.test(trimmed)) {
    return `https://www.youtube.com/watch?v=${vidid}`;
  }
  return trimmed;
}

export function normalizeTitleKey(title: string): string {
  const cleaned = title
    .toLowerCase()
    .replace(/\|.*$/g, ' ')
    .replace(/\s+-\s+(eclipsa|slowed|reverb|lofi|lo-fi|8d|4k|official|full|lyrical?|audio|video|acoustic|unplugged|cover|karaoke|instrumental|status|live|mashup).*$/g, ' ')
    .replace(/\([^)]*\)|\[[^\]]*\]/g, ' ')
    .replace(
      /\b(official|video|audio|lyrical?|lyrics?|full\s+song|full\s+audio|full\s+video|new\s+hindi|new\s+punjabi|t\s*-?\s*series|it\s*-?\s*series|zee\s+music|sony\s+music|hd|4k|8k|1080p|feat\.?|ft\.?|remix|version|song|eclipsa|slowed|reverb|lofi|lo-fi|8d|acoustic|unplugged|cover|karaoke|instrumental|status|mashup|live)\b/g,
      ' '
    )
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
  return cleaned || title.toLowerCase().trim();
}

export function isCompilationTitle(title: string): boolean {
  return /\b(jukebox|nonstop|non-stop|full\s+album|hit\s+songs\s+collection|songs\s+collection|back\s+to\s+back|best\s+of|1\s*hour|2\s*hour|playlist|megamix)\b/i.test(
    title
  );
}

export function hasTitleConflict(
  titleKey: string,
  excludedKeys: Set<string>,
  rawTitle?: string
): boolean {
  if (!titleKey && !rawTitle) return false;
  if (titleKey && excludedKeys.has(titleKey)) return true;
  const rawCleaned = rawTitle
    ? rawTitle
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, ' ')
        .trim()
    : '';
  const candTokens = titleKey.split(' ').filter((t) => t.length >= 2);
  for (const seen of excludedKeys) {
    if (!seen) continue;
    if (titleKey && Math.min(titleKey.length, seen.length) >= 7) {
      if (titleKey.startsWith(`${seen} `) || seen.startsWith(`${titleKey} `)) {
        return true;
      }
    }
    const seenTokens = seen.split(' ').filter((t) => t.length >= 2);
    if (
      candTokens.length >= 2 &&
      seenTokens.length >= 2 &&
      candTokens[0] === seenTokens[0] &&
      candTokens[1] === seenTokens[1]
    ) {
      return true;
    }
    if (rawCleaned && seen.length >= 4) {
      if (seen.length >= 6 && rawCleaned.includes(seen)) {
        return true;
      }
      if (` ${rawCleaned} `.includes(` ${seen} `)) {
        return true;
      }
    }
  }
  return false;
}

function parseDurationToSeconds(raw: unknown): number {
  if (typeof raw === 'number' && Number.isFinite(raw)) return Math.max(0, Math.floor(raw));
  if (typeof raw !== 'string') return 180;
  const parts = raw
    .trim()
    .split(':')
    .map((n) => Number(n));
  if (parts.some((n) => !Number.isFinite(n))) return 180;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return parts[0] || 180;
}

function normalizeMirrorResults(json: unknown, mirror: string): RemoteSearchTrack[] {
  if (!json || typeof json !== 'object') return [];
  const data = json as Record<string, unknown>;
  const rawList =
    (Array.isArray(data.result) && data.result) ||
    (Array.isArray(data.videos) && data.videos) ||
    (Array.isArray(data.tracks) && data.tracks) ||
    (Array.isArray(data.items) && data.items) ||
    (data.vidid || data.id ? [data] : []);

  const normalized: RemoteSearchTrack[] = [];
  const seenVidids = new Set<string>();
  for (const item of rawList) {
    if (!item || typeof item !== 'object') continue;
    const obj = item as Record<string, unknown>;
    const rawVid = String(obj.id || obj.vidid || obj.link || '').trim();
    const vidid = extractYoutubeId(rawVid) || rawVid;
    const title = String(obj.title || obj.name || '').trim();
    if (!vidid || !title || seenVidids.has(vidid)) continue;
    seenVidids.add(vidid);

    const thumbs = Array.isArray(obj.thumbnails) ? obj.thumbnails : [];
    const firstThumb =
      thumbs[0] && typeof thumbs[0] === 'object'
        ? String((thumbs[0] as Record<string, unknown>).url || '')
        : '';
    const cover = String(obj.thumbnail || obj.thumb || firstThumb || '').split('?')[0];
    const channelObj =
      obj.channel && typeof obj.channel === 'object'
        ? (obj.channel as Record<string, unknown>)
        : null;
    const artist = String(obj.artist || obj.uploader || channelObj?.name || 'YouTube Audio').trim();
    const duration = parseDurationToSeconds(
      obj.duration_sec ?? obj.duration ?? obj.duration_min ?? 180
    );

    normalized.push({
      id: `yt-${vidid}`,
      vidid,
      title,
      artist,
      duration,
      coverUrl:
        cover && isAllowedExternalBaseUrl(cover)
          ? cover
          : `https://i.ytimg.com/vi/${encodeURIComponent(vidid)}/hqdefault.jpg`,
      sourceMirror: new URL(mirror).hostname,
      streamUrl: `/api/music/stream?vidid=${encodeURIComponent(vidid)}&title=${encodeURIComponent(title)}`,
    });
  }
  return normalized.slice(0, 20);
}

async function fetchOembedTrack(vidid: string, signal?: AbortSignal): Promise<RemoteSearchTrack[]> {
  const watchUrl = `https://www.youtube.com/watch?v=${vidid}`;
  const oembedUrl = `https://www.youtube.com/oembed?url=${encodeURIComponent(watchUrl)}&format=json`;
  const resp = await fetch(oembedUrl, { signal });
  if (!resp.ok) throw new Error(`oEmbed failed: ${resp.status}`);
  const data = (await resp.json()) as {
    title?: string;
    author_name?: string;
    thumbnail_url?: string;
  };
  if (!data.title) throw new Error('oEmbed missing title');

  let duration = 210;
  try {
    const htmlResp = await fetch(watchUrl, {
      signal,
      headers: { 'User-Agent': 'Mozilla/5.0' },
    });
    if (htmlResp.ok) {
      const html = await htmlResp.text();
      const m = /"lengthSeconds":"(\d+)"/.exec(html);
      if (m) {
        duration = Math.max(10, Number(m[1]));
      }
    }
  } catch {
    // Keep default estimated duration
  }

  return [
    {
      id: `yt-${vidid}`,
      vidid,
      title: data.title,
      artist: data.author_name || 'YouTube Audio',
      duration,
      coverUrl:
        data.thumbnail_url && isAllowedExternalBaseUrl(data.thumbnail_url)
          ? data.thumbnail_url
          : `https://i.ytimg.com/vi/${encodeURIComponent(vidid)}/hqdefault.jpg`,
      sourceMirror: 'youtube.oembed',
      streamUrl: `/api/music/stream?vidid=${encodeURIComponent(vidid)}&title=${encodeURIComponent(data.title)}`,
    },
  ];
}

async function searchSingleMirror(
  mirror: string,
  query: string,
  apiKey: string,
  signal: AbortSignal
): Promise<RemoteSearchTrack[]> {
  const isUrl = /^https?:\/\//i.test(query);
  const endpoint = isUrl ? 'details' : 'search';
  const url = new URL(`${mirror}/${endpoint}`);
  if (endpoint === 'details') {
    url.searchParams.set('link', query);
  } else {
    url.searchParams.set('query', query);
    url.searchParams.set('limit', '20');
  }
  if (apiKey) url.searchParams.set('api_key', apiKey);

  const resp = await fetch(url.toString(), { signal });
  if (!resp.ok) throw new Error(`Mirror ${mirror} returned ${resp.status}`);
  const json = await resp.json();
  const parsed = normalizeMirrorResults(json, mirror);
  if (parsed.length === 0) throw new Error(`Mirror ${mirror} returned empty results`);
  return parsed;
}

async function searchViaYtdlp(query: string): Promise<RemoteSearchTrack[]> {
  if (isYtdlpDisabledOrBlocked()) {
    throw new Error('yt-dlp paused or disabled');
  }
  const target = /^https?:\/\//i.test(query) ? query : `ytsearch20:${query}`;
  const cookieFile = findYoutubeCookiesFile();
  const args = [
    '--dump-single-json',
    '--flat-playlist',
    '--no-warnings',
    '--quiet',
    '--force-ipv4',
    ...buildYtdlpAuthArgs(cookieFile),
    target,
  ];
  try {
    const { stdout } = await execFileAsync('yt-dlp', args, {
      timeout: 12_000,
      maxBuffer: 4 * 1024 * 1024,
    });
    const parsed = JSON.parse(stdout) as { entries?: unknown[]; id?: string; title?: string };
    const rawEntries = Array.isArray(parsed.entries) ? parsed.entries : parsed.id ? [parsed] : [];
    return normalizeMirrorResults({ result: rawEntries }, 'https://yt-dlp.local');
  } catch (err) {
    noteYtdlpError(err);
    throw err;
  }
}

export async function raceSearchMusic(query: string): Promise<{
  tracks: RemoteSearchTrack[];
  winningSource: string;
}> {
  const cleanQuery = canonicalizeQuery(query);
  if (!cleanQuery) {
    return { tracks: [], winningSource: 'none' };
  }

  const apiUrl = getSingleApiUrl();
  const apiKey = getMusicApiKey();
  const directVidid = extractYoutubeId(cleanQuery);

  // 1. Direct single-API lookup (+ instant YouTube oEmbed for direct links) — zero wasted racing overhead
  const controller = new AbortController();
  const apiTasks: Array<Promise<{ tracks: RemoteSearchTrack[]; winningSource: string; isApi: boolean }>> = [];
  if (apiUrl) {
    apiTasks.push(
      searchSingleMirror(apiUrl, cleanQuery, apiKey, controller.signal).then((tracks) => ({
        tracks,
        winningSource: new URL(apiUrl).hostname,
        isApi: true,
      }))
    );
  }
  if (directVidid) {
    apiTasks.push(
      fetchOembedTrack(directVidid).then((tracks) => ({
        tracks,
        winningSource: 'youtube.oembed',
        isApi: false,
      }))
    );
  }

  if (apiTasks.length > 0) {
    try {
      const winner = await Promise.any(apiTasks);
      if (!winner.isApi) controller.abort();
      return { tracks: winner.tracks, winningSource: winner.winningSource };
    } catch {
      controller.abort();
    }
  }

  // 2. Fallback to cookie-authenticated yt-dlp only if all API mirrors failed
  if (!isYtdlpDisabledOrBlocked()) {
    try {
      const tracks = await searchViaYtdlp(cleanQuery);
      if (tracks.length > 0) {
        return { tracks, winningSource: 'yt-dlp' };
      }
    } catch {
      // Handled below
    }
  }

  return { tracks: [], winningSource: 'unavailable' };
}

function isSingleSongTrack(track: RemoteSearchTrack): boolean {
  if (track.duration < 65 || track.duration > 600) return false;
  if (/\b(jukebox|mashup|nonstop|non-stop|megamix|1 hour|2 hour|playlist)\b/i.test(track.title)) {
    return false;
  }
  return true;
}

export async function getHomeStreamingFeed(forceRefresh = false): Promise<{
  sections: HomeSectionData[];
  cached: boolean;
}> {
  if (!forceRefresh && homeCache && Date.now() - homeCache.fetchedAt < HOME_CACHE_TTL_MS) {
    return { sections: homeCache.sections, cached: true };
  }

  if (forceRefresh) {
    homeRefreshCursor = (homeRefreshCursor + 1) % 10_000;
    homeCache = null;
  } else if (homeCache) {
    homeRefreshCursor = (homeRefreshCursor + 1) % 10_000;
  }

  const cursorSnapshot = homeRefreshCursor;
  const runFetch = async (): Promise<HomeSectionData[]> => {
    const results = await Promise.allSettled(
      HOME_CATEGORIES.map(async (cat, idx) => {
        const selectedQuery = pickHomeCategoryQuery(idx, cursorSnapshot);
        const { tracks } = await raceSearchMusic(selectedQuery);
        return {
          id: cat.id,
          title: cat.title,
          subtitle: cat.subtitle,
          tracks,
        } satisfies HomeSectionData;
      })
    );

    const usedVidids = new Set<string>();
    const usedTitleKeys = new Set<string>();
    const sections: HomeSectionData[] = [];
    for (let i = 0; i < HOME_CATEGORIES.length; i += 1) {
      const res = results[i];
      const cat = HOME_CATEGORIES[i];
      if (res.status === 'fulfilled' && res.value.tracks.length > 0) {
        const candidates = shuffleTracks(res.value.tracks);
        const filtered: RemoteSearchTrack[] = [];
        for (const t of candidates) {
          if (!isSingleSongTrack(t)) continue;
          const key = normalizeTitleKey(t.title);
          if (usedVidids.has(t.vidid) || usedTitleKeys.has(key)) continue;
          usedVidids.add(t.vidid);
          usedTitleKeys.add(key);
          filtered.push(t);
          if (filtered.length >= 8) break;
        }
        sections.push({
          id: cat.id,
          title: cat.title,
          subtitle: cat.subtitle,
          tracks: filtered.length > 0 ? filtered : candidates.slice(0, 8),
        });
      } else {
        sections.push({
          id: cat.id,
          title: cat.title,
          subtitle: cat.subtitle,
          tracks: [],
        });
      }
    }

    if (sections.some((s) => s.tracks.length > 0)) {
      homeCache = { sections, fetchedAt: Date.now() };
    }
    return sections;
  };

  if (forceRefresh || !homeInFlight) {
    const promise = runFetch().finally(() => {
      if (homeInFlight === promise) {
        homeInFlight = null;
      }
    });
    homeInFlight = promise;
  }

  const sections = await homeInFlight;
  return { sections, cached: false };
}

async function fetchWatchPageRelated(vidid: string): Promise<RemoteSearchTrack[]> {
  if (!/^[A-Za-z0-9_-]{11}$/.test(vidid)) return [];
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 3200);
  try {
    const resp = await fetch(`https://www.youtube.com/watch?v=${encodeURIComponent(vidid)}`, {
      signal: controller.signal,
      headers: {
        'User-Agent':
          'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9',
      },
    });
    if (!resp.ok) return [];
    const html = await resp.text();
    const results: RemoteSearchTrack[] = [];
    const seen = new Set<string>([vidid]);

    // Extract compactVideoRenderer Up-Next recommendations cleanly from watch HTML
    const rendererRe =
      /"compactVideoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"([\s\S]{0,2400}?)"title":\{(?:"accessibility":\{[^}]*\},)?"simpleText":"([^"\\]{2,180})"/g;
    let m: RegExpExecArray | null;
    while ((m = rendererRe.exec(html)) !== null && results.length < 24) {
      const relVid = m[1];
      const preSnippet = m[2] || '';
      const rawTitle = m[3].replace(/\\u0026/g, '&');
      if (!relVid || !rawTitle || seen.has(relVid) || isCompilationTitle(rawTitle)) continue;

      const tailSnippet = html.slice(m.index, Math.min(html.length, m.index + 3200));
      const lenMatch =
        /"lengthText":\{[^}]*"simpleText":"(\d{1,2}(?::\d{2}){1,2})"/.exec(preSnippet) ||
        /"lengthText":\{[^}]*"simpleText":"(\d{1,2}(?::\d{2}){1,2})"/.exec(tailSnippet);
      const duration = lenMatch ? parseDurationToSeconds(lenMatch[1]) : 210;
      if (duration < 65 || duration > 900) continue;

      seen.add(relVid);
      results.push({
        id: `yt-${relVid}`,
        vidid: relVid,
        title: rawTitle,
        artist: 'Up Next Mix',
        duration,
        coverUrl: `https://i.ytimg.com/vi/${encodeURIComponent(relVid)}/hqdefault.jpg`,
        sourceMirror: 'youtube.com',
        streamUrl: `/api/music/stream?vidid=${encodeURIComponent(relVid)}&title=${encodeURIComponent(rawTitle)}`,
      });
    }

    if (results.length === 0) {
      const lockupRe = /"videoId":"([A-Za-z0-9_-]{11})"[\s\S]{0,600}?"text":"([^"\\]{2,140})"/g;
      while ((m = lockupRe.exec(html)) !== null && results.length < 18) {
        const relVid = m[1];
        const rawTitle = m[2].replace(/\\u0026/g, '&');
        if (!relVid || !rawTitle || seen.has(relVid) || isCompilationTitle(rawTitle)) continue;
        seen.add(relVid);
        results.push({
          id: `yt-${relVid}`,
          vidid: relVid,
          title: rawTitle,
          artist: 'Recommended Mix',
          duration: 210,
          coverUrl: `https://i.ytimg.com/vi/${encodeURIComponent(relVid)}/hqdefault.jpg`,
          sourceMirror: 'youtube.com',
          streamUrl: `/api/music/stream?vidid=${encodeURIComponent(relVid)}&title=${encodeURIComponent(rawTitle)}`,
        });
      }
    }
    return results;
  } catch {
    return [];
  } finally {
    clearTimeout(timeout);
  }
}

const RELATED_DISCOVERY_SEEDS = [
  'arijit singh shreya ghoshal new hindi single official audio',
  'ap dhillon diljit dosanjh latest punjabi single audio',
  'trending bollywood 2025 romantic single track audio',
  'indie hindi acoustic chill single song official',
  'pritam vishal mishra romantic single track official audio',
  'global english pop viral single official audio',
];

export async function getRelatedTracks(params: {
  vidid?: string;
  title?: string;
  excludeVidids?: string[];
  excludeTitles?: string[];
}): Promise<RemoteSearchTrack[]> {
  const excludedVidids = new Set((params.excludeVidids || []).map((v) => v.trim()).filter(Boolean));
  if (params.vidid) excludedVidids.add(params.vidid.trim());
  const excludedTitleKeys = new Set(
    (params.excludeTitles || []).map((t) => normalizeTitleKey(t)).filter(Boolean)
  );
  if (params.title) excludedTitleKeys.add(normalizeTitleKey(params.title));

  const pool: RemoteSearchTrack[] = [];
  const acceptTrack = (track: RemoteSearchTrack): boolean => {
    if (!track.vidid || excludedVidids.has(track.vidid)) return false;
    if (isCompilationTitle(track.title)) return false;
    if (track.duration > 900 || (track.duration > 0 && track.duration < 65)) return false;
    const key = normalizeTitleKey(track.title);
    if (hasTitleConflict(key, excludedTitleKeys, track.title)) return false;
    excludedVidids.add(track.vidid);
    if (key) excludedTitleKeys.add(key);
    pool.push(track);
    return true;
  };

  // 1. Primary: Real YouTube Watch-Page "Up Next" Mix (same engine that prevents repeats in Group VC)
  const watchRelated = params.vidid ? await fetchWatchPageRelated(params.vidid.trim()) : [];
  for (const track of watchRelated) {
    acceptTrack(track);
  }

  // 2. Secondary: Rotate fresh single-track discovery queries if watch mix yields fewer than 4 fresh songs
  if (pool.length < 4) {
    const startOffset =
      (excludedVidids.size + Math.floor(Math.random() * RELATED_DISCOVERY_SEEDS.length)) %
      RELATED_DISCOVERY_SEEDS.length;
    const seedQueries: string[] = [];
    if (params.title) {
      const cleanSeed = normalizeTitleKey(params.title);
      if (cleanSeed) {
        seedQueries.push(`${cleanSeed} similar romantic single song audio`);
      }
    }
    seedQueries.push(RELATED_DISCOVERY_SEEDS[startOffset]);
    seedQueries.push(RELATED_DISCOVERY_SEEDS[(startOffset + 2) % RELATED_DISCOVERY_SEEDS.length]);

    for (const q of seedQueries) {
      const { tracks } = await raceSearchMusic(q);
      for (const t of tracks) {
        acceptTrack(t);
      }
      if (pool.length >= 8) break;
    }
  }

  return pool.slice(0, 15);
}

function cleanupStalePartFiles(prefix: string): void {
  try {
    const files = fs.readdirSync(CACHE_DIR);
    for (const file of files) {
      if (file.startsWith(prefix) && file.endsWith('.part')) {
        const full = path.resolve(CACHE_DIR, file);
        if (full.startsWith(CACHE_DIR + path.sep)) {
          fs.rmSync(full, { force: true });
        }
      }
    }
  } catch {
    // Ignore cleanup errors
  }
}

export function detectAudioContentType(filePath: string, fallback = 'audio/mpeg'): string {
  try {
    const fd = fs.openSync(filePath, 'r');
    const buf = Buffer.alloc(16);
    const bytesRead = fs.readSync(fd, buf, 0, 16, 0);
    fs.closeSync(fd);
    if (bytesRead >= 3 && buf[0] === 0x49 && buf[1] === 0x44 && buf[2] === 0x33) {
      return 'audio/mpeg'; // ID3 MP3
    }
    if (bytesRead >= 2 && buf[0] === 0xff && (buf[1] & 0xe0) === 0xe0) {
      return 'audio/mpeg'; // Raw MP3 frame sync
    }
    if (bytesRead >= 8 && buf.toString('ascii', 4, 8) === 'ftyp') {
      return fallback.startsWith('video/') ? 'video/mp4' : 'audio/mp4';
    }
    if (bytesRead >= 4 && buf.toString('ascii', 0, 4) === 'OggS') {
      return 'audio/ogg';
    }
    if (bytesRead >= 4 && buf[0] === 0x1a && buf[1] === 0x45 && buf[2] === 0xdf && buf[3] === 0xa3) {
      return fallback.startsWith('video/') ? 'video/webm' : 'audio/webm';
    }
    if (bytesRead >= 4 && buf.toString('ascii', 0, 4) === 'RIFF') {
      return 'audio/wav';
    }
  } catch {
    // Fallback below
  }
  return fallback;
}

function isCorruptTextFile(filePath: string): boolean {
  try {
    const fd = fs.openSync(filePath, 'r');
    const buf = Buffer.alloc(64);
    const bytesRead = fs.readSync(fd, buf, 0, 64, 0);
    fs.closeSync(fd);
    const head = buf.toString('utf8', 0, bytesRead).trimStart().toLowerCase();
    return head.startsWith('<!doctype') || head.startsWith('<html') || head.startsWith('{');
  } catch {
    return false;
  }
}

let ytdlpBlockedUntil = 0;
let lastCookieMtimeMs = 0;

export function findYoutubeCookiesFile(): string | null {
  const envPath = (process.env.COOKIES_FILE || process.env.YT_COOKIES_FILE || '').trim();
  if (envPath) {
    const resolved = path.resolve(envPath);
    if (fs.existsSync(resolved) && fs.statSync(resolved).size > 32) {
      return resolved;
    }
  }
  const candidates = [
    path.resolve(process.cwd(), 'cookies.txt'),
    path.resolve(process.cwd(), 'cookies', 'cookies.txt'),
    path.resolve(process.cwd(), 'telegram-bot', 'cookies.txt'),
    path.resolve(process.cwd(), 'telegram-bot', 'cookies', 'cookies.txt'),
  ];
  for (const cand of candidates) {
    try {
      if (fs.existsSync(cand) && fs.statSync(cand).isFile() && fs.statSync(cand).size > 32) {
        return cand;
      }
    } catch {
      // Ignore unreadable path
    }
  }
  for (const dir of [
    path.resolve(process.cwd(), 'cookies'),
    path.resolve(process.cwd(), 'telegram-bot', 'cookies'),
  ]) {
    try {
      if (!fs.existsSync(dir)) continue;
      const files = fs.readdirSync(dir).filter((f) => f.endsWith('.txt')).sort();
      for (const f of files) {
        const full = path.join(dir, f);
        if (fs.statSync(full).isFile() && fs.statSync(full).size > 32) {
          return full;
        }
      }
    } catch {
      // Ignore
    }
  }
  return null;
}

export function buildYtdlpAuthArgs(cookieFile: string | null = findYoutubeCookiesFile()): string[] {
  if (cookieFile) {
    return [
      '--cookies',
      cookieFile,
      '--extractor-args',
      'youtube:player_client=tv,web,mweb',
      '--sleep-requests',
      '0.5',
    ];
  }
  return ['--extractor-args', 'youtube:player_client=android,ios,mweb,web'];
}

function checkCookieFileRefresh(): void {
  const cookieFile = findYoutubeCookiesFile();
  if (!cookieFile) return;
  try {
    const mtime = fs.statSync(cookieFile).mtimeMs;
    if (mtime !== lastCookieMtimeMs) {
      lastCookieMtimeMs = mtime;
      ytdlpBlockedUntil = 0;
    }
  } catch {
    // Ignore
  }
}

function isYtdlpDisabledOrBlocked(): boolean {
  const flag = (process.env.DISABLE_YTDLP || '').trim().toLowerCase();
  if (flag === '1' || flag === 'true' || flag === 'yes') return true;
  checkCookieFileRefresh();
  return Date.now() < ytdlpBlockedUntil;
}

function noteYtdlpError(err: unknown): void {
  const msg = (err instanceof Error ? err.message : String(err || '')).toLowerCase();
  if (
    msg.includes('sign in to confirm') ||
    msg.includes('not a bot') ||
    msg.includes('use --cookies') ||
    msg.includes('enoent')
  ) {
    ytdlpBlockedUntil = Date.now() + 15 * 60 * 1000;
  }
}

function resolveMaybeRelativeUrl(rawVal: unknown, baseUrl?: string): string | null {
  if (typeof rawVal !== 'string') return null;
  const raw = rawVal.trim();
  if (!raw || /\s/.test(raw)) return null;
  if (/^https?:\/\//i.test(raw)) return raw;
  if (baseUrl && (raw.startsWith('/') || (raw.includes('/') && !/^(data|javascript):/i.test(raw)))) {
    try {
      return new URL(raw, baseUrl).toString();
    } catch {
      return null;
    }
  }
  return null;
}

export function extractMirrorDownloadUrl(
  payload: unknown,
  baseUrl?: string,
  dlType: 'audio' | 'video' = 'audio'
): string | null {
  if (!payload || typeof payload !== 'object') return null;
  const obj = payload as Record<string, unknown>;

  if (Array.isArray(obj.formats) && obj.formats.length > 0) {
    const scored: Array<{ score: number; url: string }> = [];
    for (const item of obj.formats) {
      if (!item || typeof item !== 'object') continue;
      const fmt = item as Record<string, unknown>;
      const resolved = resolveMaybeRelativeUrl(
        fmt.url || fmt.download_url || fmt.stream_url,
        baseUrl
      );
      if (!resolved) continue;
      const ftype = String(fmt.type || '').toLowerCase();
      const quality = String(fmt.quality || fmt.format_id || '').toLowerCase();
      const ext = String(fmt.ext || '').toLowerCase();
      let score = 0;
      if (dlType === 'video') {
        if (ftype === 'audio') continue;
        if (fmt.has_audio === true) score += 50;
        if (quality.includes('720')) score += 40;
        else if (quality.includes('480')) score += 30;
        else if (quality.includes('360')) score += 25;
        if (ext === 'mp4') score += 10;
      } else {
        if (ftype === 'audio') score += 50;
        if (ext === 'm4a' || ext === 'mp3' || ext === 'opus') score += 20;
      }
      scored.push({ score, url: resolved });
    }
    if (scored.length > 0) {
      scored.sort((a, b) => b.score - a.score);
      return scored[0].url;
    }
  }

  const keys =
    dlType === 'video'
      ? ['video_url', 'download_url', 'stream_url', 'url', 'link', 'mp4_url', 'audio_url']
      : ['audio_url', 'download_url', 'stream_url', 'url', 'link', 'mp3_url', 'video_url'];
  for (const key of keys) {
    const resolved = resolveMaybeRelativeUrl(obj[key], baseUrl);
    if (resolved) return resolved;
  }
  for (const nestedKey of ['result', 'data', 'response']) {
    if (obj[nestedKey] && typeof obj[nestedKey] === 'object') {
      const nested = extractMirrorDownloadUrl(obj[nestedKey], baseUrl, dlType);
      if (nested) return nested;
    }
  }
  return null;
}

async function streamResponseToFile(
  resp: globalThis.Response,
  partPath: string,
  signal: AbortSignal
): Promise<void> {
  if (!resp.body) throw new Error('Missing response body');
  const writer = fs.createWriteStream(partPath);
  const reader = resp.body.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (signal.aborted) throw new Error('Aborted');
      writer.write(Buffer.from(value));
    }
    await new Promise<void>((resolve, reject) => {
      writer.on('finish', resolve);
      writer.on('error', reject);
      writer.end();
    });
    const stat = fs.statSync(partPath);
    if (stat.size < 2048 || isCorruptTextFile(partPath)) {
      throw new Error('Downloaded stream invalid');
    }
  } catch (err) {
    writer.destroy();
    fs.rmSync(partPath, { force: true });
    throw err;
  }
}

function buildMirrorDownloadCandidates(
  mirror: string,
  vidid: string,
  dlType: 'audio' | 'video',
  apiKey: string
): string[] {
  const safeId = encodeURIComponent(vidid);
  const ytTarget = /^https?:\/\//i.test(vidid)
    ? canonicalizeQuery(vidid)
    : `https://www.youtube.com/watch?v=${vidid}`;
  const urls: string[] = [];

  if (dlType === 'video') {
    const u720 = new URL(`${mirror}/download`);
    u720.searchParams.set('query', vidid);
    u720.searchParams.set('dl_type', 'video');
    u720.searchParams.set('quality', '720');
    if (apiKey) u720.searchParams.set('api_key', apiKey);
    urls.push(u720.toString());

    if (apiKey) {
      urls.push(`${mirror}/downloads/${encodeURIComponent(apiKey)}/youtube.com/${safeId}.mp4?quality=720`);
    }

    const u360 = new URL(`${mirror}/download`);
    u360.searchParams.set('query', vidid);
    u360.searchParams.set('dl_type', 'video');
    u360.searchParams.set('quality', '360');
    if (apiKey) u360.searchParams.set('api_key', apiKey);
    urls.push(u360.toString());

    const uExt = new URL(`${mirror}/api/platform/extract`);
    uExt.searchParams.set('url', ytTarget);
    if (apiKey) uExt.searchParams.set('api_key', apiKey);
    urls.push(uExt.toString());
  } else {
    const uAud = new URL(`${mirror}/download`);
    uAud.searchParams.set('query', vidid);
    uAud.searchParams.set('dl_type', 'audio');
    if (apiKey) uAud.searchParams.set('api_key', apiKey);
    urls.push(uAud.toString());

    const uMb = new URL(`${mirror}/api/musicbot/play/${safeId}`);
    if (apiKey) uMb.searchParams.set('api_key', apiKey);
    urls.push(uMb.toString());

    if (apiKey) {
      urls.push(`${mirror}/downloads/${encodeURIComponent(apiKey)}/youtube.com/${safeId}.mp3`);
    }

    const uExt = new URL(`${mirror}/api/platform/extract`);
    uExt.searchParams.set('url', ytTarget);
    if (apiKey) uExt.searchParams.set('api_key', apiKey);
    urls.push(uExt.toString());
  }

  return urls;
}

async function downloadFromMirrorToCache(
  mirror: string,
  vidid: string,
  dlType: 'audio' | 'video',
  apiKey: string,
  partPath: string,
  signal: AbortSignal
): Promise<{ partPath: string; source: string; contentType: string }> {
  const candidates = buildMirrorDownloadCandidates(mirror, vidid, dlType, apiKey);
  const mergedSignal = AbortSignal.any([
    signal,
    AbortSignal.timeout(dlType === 'video' ? 90_000 : 30_000),
  ]);

  let lastError: Error | null = null;
  for (const candidateUrl of candidates) {
    try {
      let resp = await fetch(candidateUrl, { signal: mergedSignal });
      if (!resp.ok && resp.status !== 206) {
        throw new Error(`Mirror ${mirror} download failed: ${resp.status}`);
      }

      let ctype = (resp.headers.get('content-type') || '').toLowerCase();
      if (ctype.includes('application/json') || ctype.includes('text/plain')) {
        const json = await resp.json();
        let resolvedUrl = extractMirrorDownloadUrl(json, resp.url || candidateUrl, dlType);
        if (!resolvedUrl || !isAllowedExternalBaseUrl(resolvedUrl)) {
          throw new Error(`Mirror ${mirror} JSON lacked valid media URL`);
        }
        if (apiKey) {
          try {
            const parsedTarget = new URL(resolvedUrl);
            const parsedOrigin = new URL(resp.url || candidateUrl);
            if (
              parsedTarget.host.toLowerCase() === parsedOrigin.host.toLowerCase() &&
              !parsedTarget.pathname.includes(`/${apiKey}/`) &&
              !parsedTarget.searchParams.has('api_key')
            ) {
              parsedTarget.searchParams.set('api_key', apiKey);
              resolvedUrl = parsedTarget.toString();
            }
          } catch {
            // Keep resolvedUrl as-is
          }
        }
        resp = await fetch(resolvedUrl, { signal: mergedSignal });
        if (!resp.ok && resp.status !== 206) {
          throw new Error(`Mirror resolved media failed: ${resp.status}`);
        }
        ctype = (resp.headers.get('content-type') || '').toLowerCase();
      }

      if (ctype.includes('text/html') || ctype.includes('application/json')) {
        throw new Error(`Mirror ${mirror} returned non-media content-type ${ctype}`);
      }

      await streamResponseToFile(resp, partPath, mergedSignal);
      const fallbackMime = dlType === 'video' ? 'video/mp4' : 'audio/mpeg';
      const detectedMime = detectAudioContentType(partPath, ctype || fallbackMime);
      return { partPath, source: new URL(mirror).hostname, contentType: detectedMime };
    } catch (err) {
      if (mergedSignal.aborted) throw err;
      lastError = err instanceof Error ? err : new Error(String(err));
      fs.rmSync(partPath, { force: true });
    }
  }
  throw lastError || new Error(`Mirror ${mirror} download failed`);
}

async function downloadViaYtdlpToCache(
  vidid: string,
  dlType: 'audio' | 'video',
  partPath: string,
  signal: AbortSignal
): Promise<{ partPath: string; source: string; contentType: string }> {
  if (isYtdlpDisabledOrBlocked()) {
    throw new Error('yt-dlp paused due to server IP bot block');
  }
  const target = /^https?:\/\//i.test(vidid)
    ? canonicalizeQuery(vidid)
    : `https://www.youtube.com/watch?v=${vidid}`;
  const fmt =
    dlType === 'video'
      ? 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]/best'
      : 'bestaudio[ext=m4a]/bestaudio[ext=mp4]/bestaudio[ext=opus]/bestaudio/best';

  const cookieFile = findYoutubeCookiesFile();
  const args = [
    '-f',
    fmt,
    '--no-playlist',
    '--no-warnings',
    '--quiet',
    '--geo-bypass',
    '--no-check-certificate',
    '--force-ipv4',
    ...buildYtdlpAuthArgs(cookieFile),
    ...(dlType === 'video' ? ['--merge-output-format', 'mp4'] : []),
    '-o',
    partPath,
    target,
  ];

  try {
    await execFileAsync('yt-dlp', args, {
      signal,
      timeout: dlType === 'video' ? 60_000 : 35_000,
    });
  } catch (err) {
    noteYtdlpError(err);
    throw err;
  }
  if (!fs.existsSync(partPath) || fs.statSync(partPath).size < 2048 || isCorruptTextFile(partPath)) {
    fs.rmSync(partPath, { force: true });
    throw new Error('yt-dlp output missing');
  }
  return {
    partPath,
    source: 'yt-dlp',
    contentType: detectAudioContentType(
      partPath,
      dlType === 'video' ? 'video/mp4' : 'audio/mp4'
    ),
  };
}

const inFlightDownloads = new Map<
  string,
  Promise<{ filePath: string; source: string; contentType: string }>
>();

export function isTrackCachedOnDisk(
  vidid: string,
  dlType: 'audio' | 'video' = 'audio'
): boolean {
  const safeSlug = buildSafeTrackSlug(vidid);
  const ext = dlType === 'video' ? 'mp4' : 'media';
  const finalPath = path.resolve(CACHE_DIR, `${safeSlug}.${ext}`);
  if (!finalPath.startsWith(CACHE_DIR + path.sep)) return false;
  return (
    fs.existsSync(finalPath) &&
    fs.statSync(finalPath).size > 2048 &&
    !isCorruptTextFile(finalPath)
  );
}

async function raceDirectDownload(
  vidid: string,
  dlType: 'audio' | 'video'
): Promise<{ filePath: string; source: string; contentType: string }> {
  const safeSlug = buildSafeTrackSlug(vidid);
  const ext = dlType === 'video' ? 'mp4' : 'media';
  const finalPath = path.resolve(CACHE_DIR, `${safeSlug}.${ext}`);
  if (!finalPath.startsWith(CACHE_DIR + path.sep)) {
    throw new Error('Invalid cache path');
  }
  if (fs.existsSync(finalPath)) {
    if (fs.statSync(finalPath).size > 2048 && !isCorruptTextFile(finalPath)) {
      return {
        filePath: finalPath,
        source: 'cache',
        contentType: detectAudioContentType(
          finalPath,
          dlType === 'video' ? 'video/mp4' : 'audio/mpeg'
        ),
      };
    }
    fs.rmSync(finalPath, { force: true });
  }

  const inflightKey = `${safeSlug}:${dlType}`;
  const existing = inFlightDownloads.get(inflightKey);
  if (existing) {
    return existing;
  }

  const runPromise = (async () => {
    const apiUrl = getSingleApiUrl();
    const apiKey = getMusicApiKey();
    const raceId = crypto.randomBytes(6).toString('hex');
    const partPrefix = `.race_${safeSlug}_${raceId}`;

    // 1. Direct single-API download (zero multi-API hedge delay or mirror contention)
    if (apiUrl) {
      const ctrl = new AbortController();
      const partPath = path.resolve(CACHE_DIR, `${partPrefix}_api.${ext}.part`);
      try {
        const winner = await downloadFromMirrorToCache(
          apiUrl,
          vidid,
          dlType,
          apiKey,
          partPath,
          ctrl.signal
        );
        fs.renameSync(winner.partPath, finalPath);
        cleanupStalePartFiles(partPrefix);
        return {
          filePath: finalPath,
          source: winner.source,
          contentType: detectAudioContentType(finalPath, winner.contentType),
        };
      } catch {
        ctrl.abort();
        cleanupStalePartFiles(partPrefix);
      }
    }

    // 2. Last-resort yt-dlp fallback only if unblocked
    if (!isYtdlpDisabledOrBlocked()) {
      const ctrl = new AbortController();
      const partPath = path.resolve(CACHE_DIR, `${partPrefix}_ytdlp.${ext}.part`);
      try {
        const winner = await downloadViaYtdlpToCache(vidid, dlType, partPath, ctrl.signal);
        fs.renameSync(winner.partPath, finalPath);
        cleanupStalePartFiles(partPrefix);
        return {
          filePath: finalPath,
          source: winner.source,
          contentType: detectAudioContentType(finalPath, winner.contentType),
        };
      } catch {
        cleanupStalePartFiles(partPrefix);
      }
    }

    throw new Error('All download mirrors failed for this track.');
  })().finally(() => {
    if (inFlightDownloads.get(inflightKey) === runPromise) {
      inFlightDownloads.delete(inflightKey);
    }
  });

  inFlightDownloads.set(inflightKey, runPromise);
  return runPromise;
}

export async function raceDownloadMedia(
  vidid: string,
  dlType: 'audio' | 'video' = 'audio',
  titleHint?: string
): Promise<{ filePath: string; source: string; contentType: string }> {
  try {
    return await raceDirectDownload(vidid, dlType);
  } catch (err) {
    const cleanTitle = (titleHint || '').trim();
    if (cleanTitle) {
      const { tracks } = await raceSearchMusic(`${cleanTitle} official audio`);
      const alternatives = tracks.filter((t) => t.vidid && t.vidid !== vidid).slice(0, 2);
      for (const alt of alternatives) {
        try {
          return await raceDirectDownload(alt.vidid, dlType);
        } catch {
          // Try next alternative upload
        }
      }
    }
    throw err;
  }
}

export async function prefetchMediaTrack(
  vidid: string,
  titleHint?: string,
  dlType: 'audio' | 'video' = 'audio'
): Promise<{ cached: boolean; source: string }> {
  const cleanVid = vidid.trim();
  if (!cleanVid) return { cached: false, source: 'invalid' };
  try {
    const result = await raceDownloadMedia(cleanVid, dlType, titleHint);
    return { cached: true, source: result.source };
  } catch {
    return { cached: false, source: 'failed' };
  }
}

export async function handleAudioStreamRequest(req: Request, res: Response): Promise<void> {
  const vidid = String(req.query.vidid || req.query.query || '').trim();
  const titleHint = String(req.query.title || '').trim() || undefined;
  const dlType = req.query.dl_type === 'video' ? 'video' : 'audio';
  if (!vidid || vidid.length > 256) {
    res.status(400).json({ error: 'Missing vidid or query parameter' });
    return;
  }

  try {
    const { filePath, source, contentType } = await raceDownloadMedia(vidid, dlType, titleHint);
    const stat = fs.statSync(filePath);
    const total = stat.size;
    const range = req.headers.range;

    res.setHeader('Accept-Ranges', 'bytes');
    res.setHeader('X-Ondine-Source', source);
    res.setHeader('Content-Type', contentType);

    if (range) {
      const match = /^bytes=(\d*)-(\d*)$/.exec(range);
      if (match) {
        const start = match[1] ? Number(match[1]) : 0;
        const end = match[2] ? Number(match[2]) : total - 1;
        if (start >= total || end >= total || start > end) {
          res.status(416).setHeader('Content-Range', `bytes */${total}`).end();
          return;
        }
        res.status(206);
        res.setHeader('Content-Range', `bytes ${start}-${end}/${total}`);
        res.setHeader('Content-Length', String(end - start + 1));
        fs.createReadStream(filePath, { start, end }).pipe(res);
        return;
      }
    }

    res.setHeader('Content-Length', String(total));
    fs.createReadStream(filePath).pipe(res);
  } catch (err) {
    const message = err instanceof Error ? err.message : 'Stream unavailable';
    res.status(502).json({ error: message });
  }
}

export async function raceFetchLyrics(query: string): Promise<string | null> {
  const clean = query.trim();
  if (!clean) return null;
  const apiUrl = getSingleApiUrl();
  if (!apiUrl) return null;
  const apiKey = getMusicApiKey();

  try {
    const url = new URL(`${apiUrl}/api/lyrics`);
    url.searchParams.set('q', clean);
    if (apiKey) url.searchParams.set('api_key', apiKey);
    const resp = await fetch(url.toString(), { signal: AbortSignal.timeout(8000) });
    if (!resp.ok) return null;
    const data = (await resp.json()) as { lyrics?: string; text?: string };
    return data.lyrics || data.text || null;
  } catch {
    return null;
  }
}
