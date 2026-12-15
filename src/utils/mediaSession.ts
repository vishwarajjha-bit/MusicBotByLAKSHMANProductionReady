export interface MediaSessionTrackInfo {
  title: string;
  artist: string;
  album?: string;
  coverUrl?: string;
}

export interface MediaSessionHandlers {
  onPlay?: () => void;
  onPause?: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  onStop?: () => void;
  onSeekTo?: (seconds: number) => void;
  onSeekBackward?: (offsetSeconds: number) => void;
  onSeekForward?: (offsetSeconds: number) => void;
}

export interface MediaSessionLike {
  metadata: unknown;
  playbackState: 'none' | 'paused' | 'playing';
  setActionHandler?: (
    action: string,
    handler: ((details?: { seekTime?: number; seekOffset?: number }) => void) | null
  ) => void;
  setPositionState?: (state?: {
    duration?: number;
    playbackRate?: number;
    position?: number;
  }) => void;
}

function resolveMediaSession(override?: MediaSessionLike | null): MediaSessionLike | null {
  if (override !== undefined) return override;
  if (typeof navigator !== 'undefined' && 'mediaSession' in navigator && navigator.mediaSession) {
    return navigator.mediaSession as unknown as MediaSessionLike;
  }
  return null;
}

export function buildMediaMetadataPayload(track: MediaSessionTrackInfo): {
  title: string;
  artist: string;
  album: string;
  artwork: Array<{ src: string; sizes: string; type: string }>;
} {
  const artwork: Array<{ src: string; sizes: string; type: string }> = [];
  const cleanUrl = (track.coverUrl || '').trim();
  if (cleanUrl && /^https?:\/\//i.test(cleanUrl)) {
    artwork.push(
      { src: cleanUrl, sizes: '96x96', type: 'image/jpeg' },
      { src: cleanUrl, sizes: '256x256', type: 'image/jpeg' },
      { src: cleanUrl, sizes: '512x512', type: 'image/jpeg' }
    );
  }
  return {
    title: track.title || 'Ondine Audio',
    artist: track.artist || 'Ondine Music',
    album: track.album || 'Ondine Music',
    artwork,
  };
}

export function syncMediaSessionMetadata(
  track: MediaSessionTrackInfo | null,
  sessionOverride?: MediaSessionLike | null,
  MetadataCtor?: new (init: ReturnType<typeof buildMediaMetadataPayload>) => unknown
): boolean {
  const ms = resolveMediaSession(sessionOverride);
  if (!ms) return false;
  if (!track) {
    try {
      ms.metadata = null;
      return true;
    } catch {
      return false;
    }
  }

  const payload = buildMediaMetadataPayload(track);
  const Ctor =
    MetadataCtor ??
    (typeof window !== 'undefined' && typeof window.MediaMetadata === 'function'
      ? (window.MediaMetadata as unknown as new (
          init: ReturnType<typeof buildMediaMetadataPayload>
        ) => unknown)
      : undefined);

  try {
    ms.metadata = Ctor ? new Ctor(payload) : payload;
    return true;
  } catch {
    return false;
  }
}

export function syncMediaSessionPlaybackState(
  state: 'none' | 'paused' | 'playing',
  sessionOverride?: MediaSessionLike | null
): boolean {
  const ms = resolveMediaSession(sessionOverride);
  if (!ms) return false;
  try {
    ms.playbackState = state;
    return true;
  } catch {
    return false;
  }
}

export function syncMediaSessionPosition(
  params: { duration: number; position: number; playbackRate?: number },
  sessionOverride?: MediaSessionLike | null
): boolean {
  const ms = resolveMediaSession(sessionOverride);
  if (!ms || typeof ms.setPositionState !== 'function') return false;
  const duration = Number.isFinite(params.duration) ? Math.max(0, params.duration) : 0;
  if (duration <= 0) return false;
  const position = Number.isFinite(params.position)
    ? Math.max(0, Math.min(duration, params.position))
    : 0;
  const playbackRate =
    typeof params.playbackRate === 'number' &&
    Number.isFinite(params.playbackRate) &&
    params.playbackRate > 0
      ? params.playbackRate
      : 1;

  try {
    ms.setPositionState({ duration, position, playbackRate });
    return true;
  } catch {
    return false;
  }
}

export function registerMediaSessionHandlers(
  handlers: MediaSessionHandlers,
  sessionOverride?: MediaSessionLike | null
): () => void {
  const ms = resolveMediaSession(sessionOverride);
  if (!ms || typeof ms.setActionHandler !== 'function') {
    return () => {};
  }

  const safeBind = (
    action: string,
    fn: ((details?: { seekTime?: number; seekOffset?: number }) => void) | null
  ) => {
    try {
      ms.setActionHandler?.(action, fn);
    } catch {
      // Action unsupported in this browser
    }
  };

  const registered: string[] = [];
  const bind = (
    action: string,
    fn: ((details?: { seekTime?: number; seekOffset?: number }) => void) | null
  ) => {
    registered.push(action);
    safeBind(action, fn);
  };

  bind('play', handlers.onPlay ? () => handlers.onPlay?.() : null);
  bind('pause', handlers.onPause ? () => handlers.onPause?.() : null);
  bind('previoustrack', handlers.onPrev ? () => handlers.onPrev?.() : null);
  bind('nexttrack', handlers.onNext ? () => handlers.onNext?.() : null);
  bind('stop', handlers.onStop ? () => handlers.onStop?.() : null);
  bind(
    'seekto',
    handlers.onSeekTo
      ? (details) => {
          if (typeof details?.seekTime === 'number' && Number.isFinite(details.seekTime)) {
            handlers.onSeekTo?.(Math.max(0, details.seekTime));
          }
        }
      : null
  );
  bind(
    'seekbackward',
    handlers.onSeekBackward
      ? (details) => {
          const offset =
            typeof details?.seekOffset === 'number' && details.seekOffset > 0
              ? details.seekOffset
              : 10;
          handlers.onSeekBackward?.(offset);
        }
      : null
  );
  bind(
    'seekforward',
    handlers.onSeekForward
      ? (details) => {
          const offset =
            typeof details?.seekOffset === 'number' && details.seekOffset > 0
              ? details.seekOffset
              : 10;
          handlers.onSeekForward?.(offset);
        }
      : null
  );

  return () => {
    for (const action of registered) {
      safeBind(action, null);
    }
  };
}
