import { Lock, Music2, Pause, Play, Radio, Waves } from 'lucide-react';
import { useRef, useState, type PointerEvent } from 'react';
import type { GroupVcAccess, GroupVcSession, Track, VcActionType } from '../types/music';
import { triggerHaptic } from '../utils/haptics';
import { LiquidButton } from './LiquidSurface';
import { SyncedLyricsPanel } from './SyncedLyricsPanel';
import { emitWaterWave } from './WaterWaveCanvas';

interface WaveSurfaceViewProps {
  currentTrack: Track;
  progress: number;
  isPlaying: boolean;
  isVcMode?: boolean;
  vcSession?: GroupVcSession | null;
  vcAccess?: GroupVcAccess | null;
  onVcAction?: (action: VcActionType, payload?: Record<string, unknown>) => void;
  onSeek: (seconds: number) => void;
  onTogglePlay: () => void;
}

export function WaveSurfaceView({
  currentTrack,
  progress,
  isPlaying,
  isVcMode = false,
  vcSession = null,
  vcAccess = null,
  onVcAction,
  onSeek,
  onTogglePlay,
}: WaveSurfaceViewProps) {
  const [rippleCount, setRippleCount] = useState(0);
  const [isDraggingPond, setIsDraggingPond] = useState(false);
  const lastDragWaveRef = useRef(0);

  // Strict permission rule: Personal mode OR verified VC Admin with Manage Video Chats right
  const canControl = !isVcMode || Boolean(vcAccess?.authorized);

  const isVcIdle = Boolean(isVcMode && (!vcSession || !vcSession.currentTrack));
  const isPersonalIdle = !isVcMode && currentTrack.id === 'idle';
  const activeIsIdle = isVcMode ? isVcIdle : isPersonalIdle;

  const activeTitle =
    isVcMode && vcSession?.currentTrack
      ? vcSession.currentTrack.title
      : isVcMode
        ? 'Voice Chat Idle'
        : currentTrack.title;
  const activeArtist =
    isVcMode && vcSession?.currentTrack
      ? vcSession.currentTrack.artist
      : isVcMode
        ? vcSession?.groupTitle || 'Group Voice Chat'
        : currentTrack.artist;
  const activeCover =
    isVcMode && vcSession?.currentTrack?.coverUrl
      ? vcSession.currentTrack.coverUrl
      : activeIsIdle
        ? ''
        : currentTrack.coverUrl;
  const activeDuration =
    isVcMode && vcSession?.currentTrack
      ? vcSession.duration || vcSession.currentTrack.duration || 180
      : activeIsIdle
        ? 0
        : currentTrack.duration;
  const activeProgress = isVcMode && vcSession ? (isVcIdle ? 0 : vcSession.progress) : progress;
  const activePlaying =
    isVcMode && vcSession ? Boolean(vcSession.currentTrack && vcSession.isPlaying) : isPlaying;

  const handleLyricsSeek = (seconds: number) => {
    if (!canControl || activeIsIdle) return;
    if (isVcMode && vcSession && onVcAction) {
      onVcAction('seek', { seconds });
    } else {
      onSeek(seconds);
    }
  };

  const handleHeaderTogglePlay = () => {
    if (!canControl || activeIsIdle) return;
    if (isVcMode && vcSession && onVcAction) {
      onVcAction(activePlaying ? 'pause' : 'resume');
    } else {
      onTogglePlay();
    }
  };

  const triggerPondRipple = (x: number, y: number, intensity = 1.5) => {
    setRippleCount((c) => c + 1);
    emitWaterWave(x, y, {
      intensity,
      maxRadius: intensity > 1.2 ? 340 : 210,
      duration: intensity > 1.2 ? 1120 : 840,
      rgb: currentTrack.palette.rippleRgb,
    });
  };

  const handlePondTouch = (e: PointerEvent<HTMLButtonElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX || rect.left + rect.width / 2;
    const y = e.clientY || rect.top + rect.height / 2;
    triggerHaptic('reveal');
    setIsDraggingPond(true);
    triggerPondRipple(x, y, 1.5);
  };

  const handlePondMove = (e: PointerEvent<HTMLButtonElement>) => {
    if (!isDraggingPond) return;
    const now = performance.now();
    if (now - lastDragWaveRef.current < 85) return;
    lastDragWaveRef.current = now;
    triggerPondRipple(e.clientX, e.clientY, 0.95);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-stretch">
      {/* Real-Time Synced Lyrics Column */}
      <section
        aria-label="Live Synced Lyrics"
        className="lg:col-span-7 liquid-glass rounded-[32px] p-5 sm:p-8 flex flex-col justify-between gap-4"
      >
        <div className="flex items-center justify-between gap-4 pb-4 border-b border-white/12">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="h-12 w-12 rounded-[16px] overflow-hidden border border-white/20 bg-slate-900/80 shrink-0 flex items-center justify-center shadow-lg">
              {activeCover ? (
                <img
                  src={activeCover}
                  alt=""
                  referrerPolicy="no-referrer"
                  className="h-full w-full object-cover"
                />
              ) : (
                <Music2 className="h-5 w-5 text-sky-300/75" aria-hidden="true" />
              )}
            </div>
            <div className="min-w-0">
              <h1 className="font-display text-lg sm:text-2xl font-semibold text-white truncate">
                {activeTitle}
              </h1>
              <p className="text-xs sm:text-sm text-slate-300/85 truncate flex items-center gap-1.5">
                {isVcMode && <Radio className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />}
                <span className="truncate">
                  {activeArtist}
                  {isVcMode && vcSession?.groupTitle ? ` · ${vcSession.groupTitle}` : ''}
                </span>
              </p>
            </div>
          </div>

          {canControl && !activeIsIdle ? (
            <LiquidButton
              type="button"
              variant="primary"
              haptic="playToggle"
              onClick={handleHeaderTogglePlay}
              aria-label={activePlaying ? `Pause ${activeTitle}` : `Play ${activeTitle}`}
              className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
            >
              {activePlaying ? (
                <Pause className="h-4 w-4 fill-slate-950" aria-hidden="true" />
              ) : (
                <Play className="h-4 w-4 translate-x-[1px] fill-slate-950" aria-hidden="true" />
              )}
            </LiquidButton>
          ) : isVcMode && !canControl ? (
            <div
              className="h-9 px-3 rounded-full liquid-glass-subtle flex items-center gap-1.5 text-[11px] font-medium text-slate-300 shrink-0"
              aria-label="Read-only Group VC lyrics"
            >
              <Lock className="h-3 w-3 text-slate-400" aria-hidden="true" />
              <span>Read-only</span>
            </div>
          ) : null}
        </div>

        <SyncedLyricsPanel
          title={activeTitle}
          artist={activeArtist}
          duration={activeDuration}
          progress={activeProgress}
          isPlaying={activePlaying}
          isIdle={activeIsIdle}
          isVcMode={isVcMode}
          canControl={canControl}
          rippleRgb={currentTrack.palette.rippleRgb}
          onSeek={handleLyricsSeek}
        />
      </section>

      {/* Interactive Apple Liquid Glass Resonance Pond */}
      <section
        aria-label="Interactive Water Surface"
        className="lg:col-span-5 liquid-glass rounded-[32px] p-6 sm:p-8 flex flex-col justify-between gap-5"
      >
        <div>
          <h2 className="font-display text-lg font-semibold text-white">Liquid Resonance Pond</h2>
          <p className="text-sm text-slate-300 mt-1">
            Tap or glide across the frosted glass pond to generate multi-ring harmonic water ripples
            tuned to <span className="text-white font-medium">{activeTitle}</span>.
          </p>
        </div>

        <button
          type="button"
          onPointerDown={handlePondTouch}
          onPointerMove={handlePondMove}
          onPointerUp={() => setIsDraggingPond(false)}
          onPointerLeave={() => setIsDraggingPond(false)}
          aria-label="Tap glass pond to emit harmonic water waves"
          className="group relative flex-1 min-h-[260px] rounded-[28px] liquid-glass-elevated overflow-hidden flex flex-col items-center justify-center p-6 text-center cursor-pointer liquid-press focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 touch-none"
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 opacity-35 transition-opacity group-hover:opacity-55"
            style={{
              background: `radial-gradient(circle at 50% 50%, ${currentTrack.palette.primary}38 0%, transparent 68%)`,
            }}
          />
          <div className="relative z-10 flex flex-col items-center gap-3">
            <div className="h-16 w-16 rounded-full liquid-capsule flex items-center justify-center">
              <Waves className="h-7 w-7 text-white" aria-hidden="true" />
            </div>
            <p className="font-display text-base font-medium text-white">Tap Glass Surface</p>
            <p className="text-xs font-mono-tabular text-slate-300">
              {rippleCount === 0
                ? 'Ready for tactile wave input'
                : `${rippleCount} ${rippleCount === 1 ? 'wave' : 'waves'} emitted`}
            </p>
          </div>
        </button>
      </section>
    </div>
  );
}
