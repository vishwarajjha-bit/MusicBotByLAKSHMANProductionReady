import { Mic2, Music2, Pause, Play, Radio } from 'lucide-react';
import { triggerTelegramHaptic } from '../utils/telegramBridge';

interface FloatingMiniPlayerProps {
  title: string;
  artist: string;
  coverUrl: string;
  isPlaying: boolean;
  isVcMode: boolean;
  groupTitle?: string;
  /** True ONLY in Personal mode or for verified VC Admins */
  canControl: boolean;
  onTogglePlay: () => void;
  onOpenStage: () => void;
  onOpenLyrics: () => void;
}

/**
 * Floating Apple Music frosted capsule mini-player shown on desktop viewports when browsing
 * Home, EQ, or Crate while a track is active (respecting the 15% mobile sticky height cap).
 */
export function FloatingMiniPlayer({
  title,
  artist,
  coverUrl,
  isPlaying,
  isVcMode,
  groupTitle,
  canControl,
  onTogglePlay,
  onOpenStage,
  onOpenLyrics,
}: FloatingMiniPlayerProps) {
  return (
    <aside
      aria-label="Active playback capsule"
      data-testid="floating-mini-player"
      className="hidden md:flex fixed bottom-5 right-6 z-40 items-center gap-3 max-w-[360px] rounded-full liquid-capsule pl-2.5 pr-3 py-2"
    >
      <button
        type="button"
        onClick={() => {
          triggerTelegramHaptic('light');
          onOpenStage();
        }}
        className="flex items-center gap-3 min-w-0 flex-1 text-left rounded-full cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
      >
        <div className="h-10 w-10 rounded-full overflow-hidden border border-white/25 bg-slate-900 shrink-0 flex items-center justify-center">
          {coverUrl ? (
            <img
              src={coverUrl}
              alt=""
              referrerPolicy="no-referrer"
              className="h-full w-full object-cover"
            />
          ) : (
            <Music2 className="h-4 w-4 text-sky-300" aria-hidden="true" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-white truncate">{title}</p>
          <p className="text-[11px] text-slate-300/85 truncate flex items-center gap-1">
            {isVcMode && <Radio className="h-3 w-3 text-sky-300 shrink-0" aria-hidden="true" />}
            <span className="truncate">
              {isVcMode && groupTitle ? `${groupTitle} · ${artist}` : artist}
            </span>
          </p>
        </div>
      </button>

      <button
        type="button"
        onClick={() => {
          triggerTelegramHaptic('selection');
          onOpenLyrics();
        }}
        aria-label="Open live synced lyrics"
        className="h-9 w-9 rounded-full liquid-glass-subtle flex items-center justify-center text-slate-200 hover:text-white cursor-pointer liquid-press shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
      >
        <Mic2 className="h-4 w-4" aria-hidden="true" />
      </button>

      {canControl && (
        <button
          type="button"
          onClick={() => {
            triggerTelegramHaptic('medium');
            onTogglePlay();
          }}
          aria-label={isPlaying ? `Pause ${title}` : `Play ${title}`}
          className="h-9 w-9 rounded-full bg-white text-slate-950 hover:bg-white/90 flex items-center justify-center cursor-pointer liquid-press shrink-0 shadow-[0_4px_14px_rgba(255,255,255,0.22)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
        >
          {isPlaying ? (
            <Pause className="h-4 w-4 fill-slate-950" aria-hidden="true" />
          ) : (
            <Play className="h-4 w-4 translate-x-[1px] fill-slate-950" aria-hidden="true" />
          )}
        </button>
      )}
    </aside>
  );
}
