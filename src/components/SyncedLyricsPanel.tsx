import { Loader2, Lock, Mic2, RefreshCw } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { formatDuration, getActiveLyricIndex } from '../utils/playerLogic';
import { triggerHaptic } from '../utils/haptics';
import { emitWaterWave } from './WaterWaveCanvas';

export interface LiveLyricLine {
  time: number;
  text: string;
}

interface LyricsApiResponse {
  synced?: boolean;
  lines?: LiveLyricLine[];
  plainLyrics?: string | null;
  lyrics?: string | null;
  source?: 'lrclib' | 'lyrics_ovh' | 'mirror' | 'none';
  matchedTitle?: string;
  matchedArtist?: string;
}

interface SyncedLyricsPanelProps {
  title: string;
  artist: string;
  duration: number;
  progress: number;
  isPlaying: boolean;
  isIdle: boolean;
  isVcMode: boolean;
  /** True ONLY in Personal mode or for verified Group VC Admins with Manage Video Chats right */
  canControl: boolean;
  rippleRgb?: string;
  compact?: boolean;
  onSeek: (seconds: number) => void;
}

const CLIENT_LYRICS_CACHE = new Map<string, LyricsApiResponse>();

export function SyncedLyricsPanel({
  title,
  artist,
  duration,
  progress,
  isPlaying,
  isIdle,
  isVcMode,
  canControl,
  rippleRgb = '56, 189, 248',
  compact = false,
  onSeek,
}: SyncedLyricsPanelProps) {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<LyricsApiResponse | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [manualScrollPaused, setManualScrollPaused] = useState(false);

  const scrollBoxRef = useRef<HTMLDivElement | null>(null);
  const activeLineRef = useRef<HTMLElement | null>(null);
  const manualScrollTimerRef = useRef<number | null>(null);

  const lookupKey = useMemo(() => {
    if (isIdle || !title.trim()) return '';
    return `${title.trim().toLowerCase()}|${artist.trim().toLowerCase()}|${Math.round(duration / 5)}`;
  }, [isIdle, title, artist, duration]);

  useEffect(() => {
    if (!lookupKey) {
      setData(null);
      setLoading(false);
      return;
    }

    const cached = reloadNonce === 0 ? CLIENT_LYRICS_CACHE.get(lookupKey) : undefined;
    if (cached) {
      setData(cached);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setManualScrollPaused(false);

    const params = new URLSearchParams({
      title: title.trim(),
      artist: artist.trim(),
      duration: String(Math.max(0, Math.round(duration))),
    });

    fetch(`/api/music/lyrics?${params.toString()}`, { signal: controller.signal })
      .then((res) => (res.ok ? (res.json() as Promise<LyricsApiResponse>) : null))
      .then((payload) => {
        if (controller.signal.aborted) return;
        const normalized: LyricsApiResponse = payload || {
          synced: false,
          lines: [],
          plainLyrics: null,
          source: 'none',
        };
        const hasFoundLyrics =
          (normalized.synced && Array.isArray(normalized.lines) && normalized.lines.length > 0) ||
          Boolean((normalized.plainLyrics || normalized.lyrics || '').trim());
        if (hasFoundLyrics && normalized.source !== 'none') {
          CLIENT_LYRICS_CACHE.set(lookupKey, normalized);
        }
        setData(normalized);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setData({ synced: false, lines: [], plainLyrics: null, source: 'none' });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [lookupKey, title, artist, duration, reloadNonce]);

  const syncedLines = useMemo(
    () => (data?.synced && Array.isArray(data.lines) ? data.lines : []),
    [data]
  );

  const activeIndex = useMemo(
    () => (syncedLines.length > 0 ? getActiveLyricIndex(syncedLines, progress) : -1),
    [syncedLines, progress]
  );

  // Smooth Apple Music auto-scroll to keep the active lyric line optically centered
  useEffect(() => {
    if (manualScrollPaused || activeIndex < 0) return;
    const container = scrollBoxRef.current;
    const activeEl = activeLineRef.current;
    if (!container || !activeEl) return;

    const targetTop =
      activeEl.offsetTop - container.clientHeight / 2 + activeEl.clientHeight / 2;
    container.scrollTo({
      top: Math.max(0, targetTop),
      behavior: 'smooth',
    });
  }, [activeIndex, manualScrollPaused]);

  useEffect(() => {
    return () => {
      if (manualScrollTimerRef.current !== null) {
        window.clearTimeout(manualScrollTimerRef.current);
      }
    };
  }, []);

  const handleUserScrollIntent = () => {
    if (syncedLines.length === 0) return;
    setManualScrollPaused(true);
    if (manualScrollTimerRef.current !== null) {
      window.clearTimeout(manualScrollTimerRef.current);
    }
    manualScrollTimerRef.current = window.setTimeout(() => {
      setManualScrollPaused(false);
    }, 5500);
  };

  const handleSnapToLive = () => {
    triggerHaptic('selection');
    setManualScrollPaused(false);
    const container = scrollBoxRef.current;
    const activeEl = activeLineRef.current;
    if (container && activeEl) {
      const targetTop =
        activeEl.offsetTop - container.clientHeight / 2 + activeEl.clientHeight / 2;
      container.scrollTo({ top: Math.max(0, targetTop), behavior: 'smooth' });
    }
  };

  const plainLines = useMemo(() => {
    const raw = (data?.plainLyrics || data?.lyrics || '').trim();
    if (!raw) return [];
    return raw.split(/\r?\n/);
  }, [data]);

  const heightClass = compact ? 'h-[310px] sm:h-[360px]' : 'h-[400px] sm:h-[470px]';

  if (isIdle) {
    return (
      <div
        data-testid="synced-lyrics-panel"
        className={`${heightClass} flex flex-col items-center justify-center text-center px-6`}
      >
        <div className="h-12 w-12 rounded-full liquid-glass-subtle flex items-center justify-center mb-3">
          <Mic2 className="h-5 w-5 text-sky-300/80" aria-hidden="true" />
        </div>
        <p className="font-display text-base font-medium text-white">Live Synced Lyrics</p>
        <p className="mt-1 text-xs sm:text-sm text-slate-400 max-w-xs">
          Start playing a song in Personal mode or Group VC to follow real-time lyrics here.
        </p>
      </div>
    );
  }

  return (
    <div data-testid="synced-lyrics-panel" className="relative flex flex-col">
      {/* Compact Header Metadata */}
      <div className="flex items-center justify-between gap-3 pb-3">
        <div className="min-w-0 flex items-center gap-2 text-xs text-slate-300">
          <Mic2 className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
          <span className="truncate font-medium text-white">
            {syncedLines.length > 0
              ? 'Time-Synced Lyrics'
              : plainLines.length > 0
                ? 'Lyrics'
                : 'Searching Lyrics'}
          </span>
          <span aria-hidden="true" className="hidden sm:inline text-slate-500">
            ·
          </span>
          <span className="hidden sm:inline text-slate-400 truncate">
            {isVcMode
              ? canControl
                ? 'Tap line to seek VC'
                : 'Read-only live view'
              : 'Tap line to seek'}
          </span>
        </div>

        <button
          type="button"
          onClick={() => {
            triggerHaptic('tap');
            CLIENT_LYRICS_CACHE.delete(lookupKey);
            setReloadNonce((n) => n + 1);
          }}
          aria-label="Refresh synced lyrics"
          className="min-h-[34px] min-w-[34px] rounded-full liquid-glass-subtle flex items-center justify-center text-slate-300 hover:text-white cursor-pointer liquid-press shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        </button>
      </div>

      {/* Main Frosted Lyrics Viewport */}
      <div className="relative">
        {loading ? (
          <div className={`${heightClass} flex flex-col justify-center gap-4 px-3`}>
            <div className="flex items-center gap-2 text-xs text-sky-200/90 mb-1">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              <span>Fetching live lyrics for {title}…</span>
            </div>
            {[72, 90, 64, 84, 58].map((w, i) => (
              <div
                key={i}
                className="h-6 rounded-full bg-white/[0.08] animate-pulse"
                style={{ width: `${w}%` }}
              />
            ))}
          </div>
        ) : syncedLines.length > 0 ? (
          <div
            ref={scrollBoxRef}
            onWheel={handleUserScrollIntent}
            onTouchMove={handleUserScrollIntent}
            className={`${heightClass} overflow-y-auto lyrics-mask-fade px-1.5 sm:px-2 py-12 space-y-2.5 scroll-smooth`}
          >
            {syncedLines.map((line, idx) => {
              const isActive = idx === activeIndex;
              const distance = activeIndex >= 0 ? Math.abs(idx - activeIndex) : 2;
              const isPast = activeIndex >= 0 && idx < activeIndex;

              const opticalClasses = isActive
                ? 'text-white font-semibold text-lg sm:text-2xl opacity-100 scale-[1.015] bg-white/[0.11] border border-white/20 shadow-[inset_0_1px_0_rgba(255,255,255,0.28)]'
                : distance === 1
                  ? 'text-slate-200/75 font-medium text-base sm:text-lg opacity-65 border border-transparent'
                  : isPast
                    ? 'text-slate-300/45 font-medium text-base sm:text-lg opacity-40 border border-transparent'
                    : 'text-slate-300/55 font-medium text-base sm:text-lg opacity-45 blur-[0.4px] border border-transparent';

              if (canControl) {
                return (
                  <button
                    key={`${line.time}-${idx}`}
                    ref={(el) => {
                      if (isActive) activeLineRef.current = el;
                    }}
                    type="button"
                    data-lyric-active={isActive ? 'true' : 'false'}
                    onClick={(e) => {
                      const rect = e.currentTarget.getBoundingClientRect();
                      triggerHaptic('scrub');
                      emitWaterWave(rect.left + 28, rect.top + rect.height / 2, {
                        intensity: 0.9,
                        maxRadius: 190,
                        duration: 620,
                        rgb: rippleRgb,
                      });
                      setManualScrollPaused(false);
                      onSeek(Math.floor(line.time));
                    }}
                    className={`w-full text-left rounded-[22px] px-4 py-3 transition-all duration-300 ease-out origin-left cursor-pointer hover:opacity-100 hover:blur-none hover:bg-white/[0.08] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${opticalClasses}`}
                  >
                    <span className="block font-display leading-snug">{line.text}</span>
                  </button>
                );
              }

              // Strictly read-only for Group VC non-admin members (zero playback control)
              return (
                <div
                  key={`${line.time}-${idx}`}
                  ref={(el) => {
                    if (isActive) activeLineRef.current = el;
                  }}
                  data-lyric-active={isActive ? 'true' : 'false'}
                  data-lyric-readonly="true"
                  className={`w-full text-left rounded-[22px] px-4 py-3 transition-all duration-300 ease-out origin-left select-text ${opticalClasses}`}
                >
                  <span className="block font-display leading-snug">{line.text}</span>
                </div>
              );
            })}
          </div>
        ) : plainLines.length > 0 ? (
          <div
            className={`${heightClass} overflow-y-auto lyrics-mask-fade px-3 py-6 space-y-2 text-slate-200/90`}
          >
            {plainLines.map((line, i) =>
              line.trim() ? (
                <p key={i} className="font-display text-base sm:text-lg leading-relaxed">
                  {line}
                </p>
              ) : (
                <div key={i} className="h-3" aria-hidden="true" />
              )
            )}
          </div>
        ) : (
          <div className={`${heightClass} flex flex-col items-center justify-center text-center px-6`}>
            <div className="h-12 w-12 rounded-full liquid-glass-subtle flex items-center justify-center mb-3">
              <Mic2 className="h-5 w-5 text-slate-400" aria-hidden="true" />
            </div>
            <p className="font-display text-base font-medium text-white">
              Synced lyrics unavailable for this track
            </p>
            <p className="mt-1 text-xs text-slate-400 max-w-xs">
              Live lyrics appear automatically when time-synced verses match this recording.
            </p>
          </div>
        )}

        {/* Floating Capsule to Snap Back to Active Live Line */}
        {manualScrollPaused && syncedLines.length > 0 && isPlaying && (
          <div className="pointer-events-none absolute bottom-3 inset-x-0 flex justify-center">
            <button
              type="button"
              onClick={handleSnapToLive}
              className="pointer-events-auto h-9 px-4 rounded-full liquid-capsule text-xs font-medium text-white cursor-pointer liquid-press focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
            >
              Sync to Live Line
            </button>
          </div>
        )}
      </div>

      {/* Calm Footer Strip */}
      <div className="pt-3 mt-1 border-t border-white/10 flex items-center justify-between gap-2 text-[11px] sm:text-xs text-slate-400">
        <span className="flex items-center gap-1.5 truncate">
          {isVcMode && !canControl && (
            <Lock className="h-3 w-3 text-slate-400 shrink-0" aria-hidden="true" />
          )}
          <span className="truncate">
            {isVcMode && !canControl
              ? 'Live synced lyrics · Playback controls are VC Admin only'
              : syncedLines.length > 0
                ? 'Tap any lyric line to jump playback'
                : 'Live lyrics sync'}
          </span>
        </span>
        <span className="font-mono-tabular shrink-0 text-slate-300">
          {formatDuration(progress)} / {formatDuration(duration)}
        </span>
      </div>
    </div>
  );
}
