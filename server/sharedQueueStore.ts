import crypto from 'node:crypto';

export interface StoredSharedQueueTrack {
  id: string;
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  streamType: 'audio' | 'video';
}

export interface StoredSharedQueue {
  id: string;
  token: string;
  title: string;
  sharedBy: string;
  sourceMode: 'personal' | 'group_vc';
  tracks: StoredSharedQueueTrack[];
  createdAt: number;
  expiresAt: number;
}

const MAX_STORED_QUEUES = 500;
const MAX_TRACKS_PER_QUEUE = 50;
const QUEUE_TTL_MS = 7 * 24 * 60 * 60 * 1000; // 7 days

const sharedQueues = new Map<string, StoredSharedQueue>();

function pruneExpired(now = Date.now()): void {
  for (const [id, entry] of sharedQueues.entries()) {
    if (entry.expiresAt <= now) {
      sharedQueues.delete(id);
    }
  }
  while (sharedQueues.size >= MAX_STORED_QUEUES) {
    const oldestKey = sharedQueues.keys().next().value;
    if (!oldestKey) break;
    sharedQueues.delete(oldestKey);
  }
}

function generateShortId(): string {
  // 10-char strictly URL-safe Telegram start/startapp compatible ID [A-Za-z0-9_-]
  return crypto.randomBytes(8).toString('base64url').slice(0, 10);
}

export function sanitizeSharedQueueTracks(rawTracks: unknown): StoredSharedQueueTrack[] {
  if (!Array.isArray(rawTracks)) return [];
  const out: StoredSharedQueueTrack[] = [];

  for (const item of rawTracks) {
    if (!item || typeof item !== 'object') continue;
    const obj = item as Record<string, unknown>;
    const rawVidid = String(obj.vidid || obj.id || '').trim().slice(0, 80);
    const title = String(obj.title || '').trim().slice(0, 160);
    if (!rawVidid || !title) continue;

    const cleanVidid = rawVidid.startsWith('yt-') ? rawVidid.slice(3) : rawVidid;
    const id = String(obj.id || `yt-${cleanVidid}`).trim().slice(0, 90);
    const artist = String(obj.artist || 'Unknown Artist').trim().slice(0, 120);
    const durationNum = Number(obj.duration);
    const duration = Number.isFinite(durationNum) && durationNum > 0 ? Math.min(43200, Math.floor(durationNum)) : 0;
    const coverRaw = String(obj.coverUrl || '').trim().slice(0, 500);
    const coverUrl = /^https?:\/\//i.test(coverRaw) ? coverRaw : '';
    const streamType = obj.streamType === 'video' ? 'video' : 'audio';

    out.push({
      id,
      vidid: cleanVidid,
      title,
      artist,
      duration,
      coverUrl,
      streamType,
    });
    if (out.length >= MAX_TRACKS_PER_QUEUE) break;
  }

  return out;
}

export function createSharedQueueSnapshot(input: {
  tracks: unknown;
  title?: unknown;
  sharedBy?: unknown;
  sourceMode?: unknown;
}): StoredSharedQueue | null {
  const tracks = sanitizeSharedQueueTracks(input.tracks);
  if (tracks.length === 0) return null;

  const now = Date.now();
  pruneExpired(now);

  let id = generateShortId();
  while (sharedQueues.has(id)) {
    id = generateShortId();
  }

  const title = String(input.title || 'Shared Queue').trim().slice(0, 80) || 'Shared Queue';
  const sharedBy = String(input.sharedBy || 'Ondine Listener').trim().slice(0, 60) || 'Ondine Listener';
  const sourceMode = input.sourceMode === 'group_vc' ? 'group_vc' : 'personal';

  const record: StoredSharedQueue = {
    id,
    token: `sq_${id}`,
    title,
    sharedBy,
    sourceMode,
    tracks,
    createdAt: now,
    expiresAt: now + QUEUE_TTL_MS,
  };

  sharedQueues.set(id, record);
  return record;
}

export function getSharedQueueSnapshot(rawId: string): StoredSharedQueue | null {
  const cleaned = String(rawId || '').trim().replace(/^sq_/, '');
  if (!/^[A-Za-z0-9_-]{6,32}$/.test(cleaned)) return null;
  const entry = sharedQueues.get(cleaned);
  if (!entry) return null;
  if (entry.expiresAt <= Date.now()) {
    sharedQueues.delete(cleaned);
    return null;
  }
  return entry;
}
