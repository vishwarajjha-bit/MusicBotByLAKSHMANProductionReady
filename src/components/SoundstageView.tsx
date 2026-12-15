import {
  Disc3,
  Headphones,
  Heart,
  ListMusic,
  ListPlus,
  Loader2,
  Lock,
  Mic2,
  Moon,
  Music2,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Repeat,
  Repeat1,
  RotateCcw,
  Search,
  ShieldCheck,
  Shuffle,
  SkipBack,
  SkipForward,
  Sliders,
  Sparkles,
  Square,
  Users,
  Video,
  Wand2,
} from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import type {
  EqPresetName,
  GroupVcAccess,
  GroupVcSession,
  RepeatMode,
  SpatialProfile,
  Track,
  VcActionType,
  VcFxMode,
  VcSleepTimer,
  VcStreamType,
} from '../types/music';
import { formatDuration, mapRemoteItemToTrack } from '../utils/playerLogic';
import { sanitizeDisplayText } from '../utils/textSanitizer';
import { triggerHaptic } from '../utils/haptics';
import { DraggableQueueList, type QueueDisplayItem } from './DraggableQueueList';
import { LiquidButton } from './LiquidSurface';
import { SegmentedGlass, type SegmentedOption } from './SegmentedGlass';
import { SyncedLyricsPanel } from './SyncedLyricsPanel';

interface SoundstageViewProps {
  currentTrack: Track;
  isPlaying: boolean;
  progress: number;
  isBuffering: boolean;
  streamError: string | null;
  autoSkipNotice?: string | null;
  shuffle: boolean;
  repeatMode: RepeatMode;
  autoplayEnabled: boolean;
  spatialProfile: SpatialProfile;
  eqPreset: EqPresetName;
  likedIds: string[];
  queue: Track[];
  vcSession: GroupVcSession | null;
  vcAccess: GroupVcAccess | null;
  isVcMode: boolean;
  vcStreamType?: VcStreamType;
  vcControlError: string | null;
  onChangeVcStreamType?: (mode: VcStreamType) => void;
  onExitVcMode: () => void;
  onRetryVcAccess?: () => void;
  onVcAction: (action: VcActionType, payload?: Record<string, unknown>) => void;
  onTogglePlay: () => void;
  onNext: () => void;
  onPrev: () => void;
  onSeek: (seconds: number) => void;
  onToggleShuffle: () => void;
  onCycleRepeat: () => void;
  onToggleAutoplay: () => void;
  onChangeSpatial: (profile: SpatialProfile) => void;
  onToggleLike: (trackId: string) => void;
  onPlayTrack: (trackId: string) => void;
  onRemoveFromQueue: (trackId: string) => void;
  onReorderQueue?: (fromIndex: number, toIndex: number) => void;
  onOpenCurrents: () => void;
  onOpenLyrics: () => void;
  onOpenEq: () => void;
  onOpenPlaylistPicker?: (track: Track) => void;
}

const SPATIAL_OPTIONS: SegmentedOption<SpatialProfile>[] = [
  { value: 'Pure Stereo', label: 'Pure Stereo' },
  { value: 'Glass Hall', label: 'Glass Hall' },
  { value: 'Warm Analog', label: 'Warm Analog' },
];

const VC_SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2];

const VC_FX_OPTIONS: Array<{ id: VcFxMode; label: string }> = [
  { id: 'normal', label: 'Normal' },
  { id: 'slowed', label: 'Slowed' },
  { id: 'bass', label: 'Bass' },
  { id: 'nightcore', label: 'Nightcore' },
  { id: '8d', label: '8D' },
];

const VC_SLEEP_OPTIONS: Array<{ spec: string; label: string }> = [
  { spec: 'off', label: 'Off' },
  { spec: '15m', label: '15m' },
  { spec: '30m', label: '30m' },
  { spec: '1h', label: '1h' },
  { spec: '3songs', label: '3 Songs' },
];

function formatSleepBadge(timer?: VcSleepTimer | null): string {
  if (!timer) return 'Off';
  if (timer.mode === 'songs' && typeof timer.remainingSongs === 'number' && timer.remainingSongs > 0) {
    return `${timer.remainingSongs} ${timer.remainingSongs === 1 ? 'song' : 'songs'} left`;
  }
  if (timer.mode === 'time' && typeof timer.remainingSeconds === 'number' && timer.remainingSeconds > 0) {
    const mins = Math.max(1, Math.ceil(timer.remainingSeconds / 60));
    return `${mins}m left`;
  }
  return 'Active';
}

export function SoundstageView({
  currentTrack,
  isPlaying,
  progress,
  isBuffering,
  streamError,
  autoSkipNotice = null,
  shuffle,
  repeatMode,
  autoplayEnabled,
  spatialProfile,
  eqPreset,
  likedIds,
  queue,
  vcSession,
  vcAccess,
  isVcMode,
  vcStreamType = 'audio',
  vcControlError,
  onChangeVcStreamType,
  onExitVcMode,
  onRetryVcAccess,
  onVcAction,
  onTogglePlay,
  onNext,
  onPrev,
  onSeek,
  onToggleShuffle,
  onCycleRepeat,
  onToggleAutoplay,
  onChangeSpatial,
  onToggleLike,
  onPlayTrack,
  onRemoveFromQueue,
  onReorderQueue,
  onOpenCurrents,
  onOpenLyrics,
  onOpenEq,
  onOpenPlaylistPicker,
}: SoundstageViewProps) {
  const isAdminVerified = Boolean(isVcMode && vcAccess?.authorized);
  const canQueueInVc = Boolean(isVcMode && (vcAccess?.authorized || vcAccess?.canEnqueue));
  const isVcLocked = Boolean(isVcMode && !vcAccess?.authorized);
  const isVcIdle = Boolean(isVcMode && (!vcSession || !vcSession.currentTrack));
  const isVcCurrentVideo = Boolean(
    isVcMode &&
      vcSession?.currentTrack &&
      (vcSession.videoMode || vcSession.currentTrack.streamType === 'video')
  );
  const isVideoRequestMode = vcStreamType === 'video';
  const isIdle = !isVcMode && currentTrack.id === 'idle';

  const activeTitle =
    isVcMode && vcSession?.currentTrack
      ? sanitizeDisplayText(vcSession.currentTrack.title, 'Untitled Track')
      : isVcMode
        ? 'Voice Chat Ended or Idle'
        : sanitizeDisplayText(currentTrack.title, 'Untitled Track');
  const activeArtist =
    isVcMode && vcSession?.currentTrack
      ? sanitizeDisplayText(vcSession.currentTrack.artist, 'YouTube Audio')
      : isVcMode
        ? 'Start a Voice Chat & search below or use /play in group'
        : sanitizeDisplayText(currentTrack.artist, 'YouTube Audio');
  const activeCover =
    isVcMode && vcSession?.currentTrack?.coverUrl
      ? vcSession.currentTrack.coverUrl
      : isVcIdle
        ? ''
        : currentTrack.coverUrl;
  const activeDuration =
    isVcMode && vcSession?.currentTrack
      ? vcSession.duration || vcSession.currentTrack.duration || 180
      : isVcIdle
        ? 0
        : currentTrack.duration;
  const activeProgress = isVcMode && vcSession ? (isVcIdle ? 0 : vcSession.progress) : progress;
  const activePlaying = isVcMode && vcSession ? Boolean(vcSession.currentTrack && vcSession.isPlaying) : isPlaying;

  // Debounced slider drag state so scrubbing does not fire continuous jump seeks
  const [seekDraft, setSeekDraft] = useState<number | null>(null);
  const [stageSurface, setStageSurface] = useState<'cover' | 'lyrics'>('cover');
  const displayedProgress = seekDraft !== null ? seekDraft : activeProgress;

  useEffect(() => {
    setSeekDraft(null);
  }, [activeTitle, isVcMode]);

  // Inline VC Search / Play via Link box
  const [vcQuery, setVcQuery] = useState('');
  const [vcSearching, setVcSearching] = useState(false);
  const [vcSearchResults, setVcSearchResults] = useState<Track[]>([]);
  const [vcSearchError, setVcSearchError] = useState<string | null>(null);

  const isLiked = likedIds.includes(currentTrack.id);
  const ratio = activeDuration > 0 ? Math.min(displayedProgress / activeDuration, 1) : 0;

  const commitSeekValue = (sec: number) => {
    setSeekDraft(null);
    if (isVcLocked || isIdle) return;
    triggerHaptic('scrub');
    if (isVcMode && vcSession) {
      onVcAction('seek', { seconds: sec });
    } else {
      onSeek(sec);
    }
  };

  const handleWaveformScrub = (index: number, totalBars: number) => {
    if (isVcLocked || isIdle || activeDuration <= 0) return;
    const targetTime = Math.floor(((index + 0.5) / totalBars) * activeDuration);
    commitSeekValue(targetTime);
  };

  const handleVcSearchSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const q = vcQuery.trim();
    if (!q || !canQueueInVc) return;
    setVcSearching(true);
    setVcSearchError(null);
    try {
      const res = await fetch(`/api/music/search?q=${encodeURIComponent(q)}`);
      if (!res.ok) throw new Error('Search failed');
      const data = (await res.json()) as {
        tracks?: Array<{
          id: string;
          vidid: string;
          title: string;
          artist: string;
          duration: number;
          coverUrl: string;
          sourceMirror: string;
          streamUrl: string;
        }>;
      };
      const mapped = (data.tracks || []).slice(0, 6).map((item, idx) => mapRemoteItemToTrack(item, idx));
      setVcSearchResults(mapped);
      if (mapped.length === 0) {
        setVcSearchError('No streamable match found for that query or link.');
      }
    } catch {
      setVcSearchError('Unable to search right now. Please try again.');
    } finally {
      setVcSearching(false);
    }
  };

  const dispatchVcTrack = (
    track: Track,
    action: 'play_next' | 'play' | 'enqueue',
    streamType: VcStreamType = vcStreamType
  ) => {
    if (!vcSession) return;
    if (action === 'enqueue' ? !canQueueInVc : isVcLocked) return;
    onVcAction(action, {
      track: {
        vidid: track.vidid || track.id,
        title: track.title,
        artist: track.artist,
        duration: track.duration,
        coverUrl: track.coverUrl,
        requestedBy: vcAccess?.userName || 'Group Member',
        streamType,
      },
    });
    setVcSearchResults([]);
    setVcQuery('');
  };

  return (
    <div className="space-y-5">
      {/* Group Voice Chat Header Strip */}
      {isVcMode && vcSession && (
        <section
          aria-label="Group Voice Chat Session"
          className="liquid-glass rounded-[28px] p-4 sm:px-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        >
          <div className="min-w-0 space-y-1">
            <div className="flex items-center gap-2 text-xs font-mono-tabular text-sky-200">
              {isAdminVerified ? (
                <ShieldCheck className="h-4 w-4 text-emerald-300 shrink-0" aria-hidden="true" />
              ) : canQueueInVc ? (
                <Users className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
              ) : (
                <Lock className="h-4 w-4 text-amber-300 shrink-0" aria-hidden="true" />
              )}
              <span>
                {isAdminVerified
                  ? `Group VC Admin Control · ${sanitizeDisplayText(vcAccess?.userName, 'Admin')}`
                  : canQueueInVc
                    ? `Group Member · Queue & Lyrics Open (Playback Admin-Only)`
                    : 'Admin-Only Group VC · Controls Locked'}
              </span>
            </div>
            <h2 className="font-display text-lg font-semibold text-white truncate flex items-center gap-2">
              <Radio className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
              <span className="truncate">{sanitizeDisplayText(vcSession.groupTitle, 'Group Voice Chat')}</span>
              {typeof vcSession.listenersCount === 'number' && vcSession.listenersCount > 0 && (
                <span className="text-xs font-mono-tabular font-normal text-slate-300 shrink-0">
                  · {vcSession.listenersCount} listening
                </span>
              )}
            </h2>
            {isVcLocked && (
              <p className="text-xs text-slate-300/90">
                {vcAccess?.reason ||
                  'Playback controls are admin-only, but you can follow live lyrics, add songs to the queue, or switch to Personal Home.'}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0 self-start sm:self-auto">
            {isVcLocked && onRetryVcAccess && (
              <LiquidButton
                type="button"
                variant="glass"
                onClick={onRetryVcAccess}
                className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
              >
                <RefreshCw className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                <span>Retry Admin Check</span>
              </LiquidButton>
            )}
            <LiquidButton
              type="button"
              variant="subtle"
              onClick={onExitVcMode}
              className="h-10 px-4.5 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
            >
              <Headphones className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Switch to Personal Home</span>
            </LiquidButton>
          </div>
        </section>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-stretch">
        {/* Primary Spatial Acoustic Lens */}
        <section
          aria-label="Acoustic Soundstage"
          className="lg:col-span-7 liquid-glass rounded-[32px] p-5 sm:p-8 flex flex-col justify-between relative overflow-hidden"
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 opacity-20 transition-colors duration-700"
            style={{
              background: `radial-gradient(circle at 15% 15%, ${currentTrack.palette.primary}66 0%, transparent 52%), radial-gradient(circle at 85% 88%, ${currentTrack.palette.secondary}88 0%, transparent 55%)`,
            }}
          />

          {/* Top Track Metadata Strip */}
          <div className="relative z-10 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 sm:gap-2 text-[11px] sm:text-xs text-slate-300/85 font-mono-tabular truncate min-w-0">
              {isVcCurrentVideo && (
                <Video className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
              )}
              <span className="hidden sm:inline truncate">
                {isVcMode
                  ? `${isVcCurrentVideo ? 'Group VC Video' : 'Group VC'} · ${vcSession?.speed ?? 1}x Speed`
                  : isIdle
                    ? 'Ondine Audio'
                    : 'Ondine Hi-Fi'}
              </span>
              <span className="hidden sm:inline" aria-hidden="true">·</span>
              <span className="shrink-0">
                {isBuffering
                  ? 'Buffering'
                  : isVcMode
                    ? isVcIdle
                      ? 'VC Ended'
                      : activePlaying
                        ? 'On Air'
                        : 'Paused'
                    : isIdle
                      ? 'Ready'
                      : activePlaying
                        ? 'Playing'
                        : 'Paused'}
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {/* Inline Apple Music Cover | Lyrics Capsule Switcher */}
              <div
                role="group"
                aria-label="Now Playing display mode"
                className="inline-flex items-center gap-0.5 rounded-full liquid-glass-subtle p-0.5"
              >
                <button
                  type="button"
                  aria-pressed={stageSurface === 'cover'}
                  onClick={() => {
                    triggerHaptic('selection');
                    setStageSurface('cover');
                  }}
                  className={`h-8 px-3 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center gap-1.5 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                    stageSurface === 'cover'
                      ? 'bg-white text-slate-950 shadow-sm'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  <Disc3 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Cover</span>
                </button>
                <button
                  type="button"
                  aria-pressed={stageSurface === 'lyrics'}
                  onClick={() => {
                    triggerHaptic('selection');
                    setStageSurface('lyrics');
                  }}
                  className={`h-8 px-3 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center gap-1.5 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                    stageSurface === 'lyrics'
                      ? 'bg-white text-slate-950 shadow-sm'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  <Mic2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Lyrics</span>
                </button>
              </div>

              <LiquidButton
                type="button"
                variant="subtle"
                onClick={onOpenEq}
                aria-label={`Open Equalizer (Current preset: ${eqPreset})`}
                className="h-9 px-3.5 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
              >
                <Sliders className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                <span className="hidden sm:inline">EQ · {eqPreset}</span>
                <span className="sm:hidden">EQ</span>
              </LiquidButton>

              <LiquidButton
                type="button"
                variant="subtle"
                onClick={onOpenLyrics}
                aria-label="Open full-screen Lyrics and Resonance Pond"
                className="hidden sm:inline-flex h-9 px-3.5 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Full Lyrics</span>
              </LiquidButton>
            </div>
          </div>

          {/* Centerpiece: Refractive Glass Disc OR Inline Live Synced Lyrics */}
          {stageSurface === 'lyrics' ? (
            <div className="relative z-10 my-4 sm:my-5 flex-1 flex flex-col justify-center">
              <div className="mb-3 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="h-10 w-10 rounded-full overflow-hidden border border-white/25 bg-slate-900 shrink-0 flex items-center justify-center">
                    {activeCover ? (
                      <img
                        src={activeCover}
                        alt=""
                        referrerPolicy="no-referrer"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <Music2 className="h-4 w-4 text-sky-300/70" aria-hidden="true" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <h1 className="font-display text-base sm:text-lg font-semibold text-white truncate">
                      {activeTitle}
                    </h1>
                    <p className="text-xs text-slate-300/85 truncate">{activeArtist}</p>
                  </div>
                </div>
                {!isVcMode && !isIdle && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    {onOpenPlaylistPicker && (
                      <LiquidButton
                        type="button"
                        variant="subtle"
                        haptic="selection"
                        onClick={() => onOpenPlaylistPicker(currentTrack)}
                        aria-label={`Add ${currentTrack.title} to playlist`}
                        className="h-10 w-10 min-h-[40px] min-w-[40px] aspect-square rounded-full p-0 shrink-0"
                      >
                        <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                      </LiquidButton>
                    )}
                    <LiquidButton
                      type="button"
                      variant="subtle"
                      haptic="like"
                      onClick={() => onToggleLike(currentTrack.id)}
                      aria-label={isLiked ? `Unlike ${currentTrack.title}` : `Like ${currentTrack.title}`}
                      aria-pressed={isLiked}
                      className="h-10 w-10 min-h-[40px] min-w-[40px] aspect-square rounded-full p-0 shrink-0"
                    >
                      <Heart
                        className={`h-4 w-4 transition-colors ${
                          isLiked ? 'fill-rose-400 text-rose-400' : 'text-slate-200'
                        }`}
                        aria-hidden="true"
                      />
                    </LiquidButton>
                  </div>
                )}
              </div>

              <div className="rounded-[26px] liquid-glass-subtle p-3.5 sm:p-4">
                <SyncedLyricsPanel
                  title={activeTitle}
                  artist={activeArtist}
                  duration={activeDuration}
                  progress={displayedProgress}
                  isPlaying={activePlaying}
                  isIdle={isVcMode ? isVcIdle : isIdle}
                  isVcMode={isVcMode}
                  canControl={!isVcLocked}
                  rippleRgb={currentTrack.palette.rippleRgb}
                  compact={true}
                  onSeek={commitSeekValue}
                />
              </div>

              {(vcControlError || streamError || autoSkipNotice) && (
                <p
                  className={`mt-2.5 text-center text-xs ${
                    vcControlError || streamError ? 'text-amber-200' : 'text-sky-200'
                  }`}
                  role={vcControlError || streamError ? 'alert' : 'status'}
                >
                  {vcControlError || streamError || autoSkipNotice}
                </p>
              )}
            </div>
          ) : (
          <div className="relative z-10 my-5 sm:my-8 flex flex-col items-center text-center">
            <div
              data-testid="cover-art-showcase"
              className="relative flex items-center justify-center rounded-full p-2.5 sm:p-3 liquid-glass-elevated select-none"
            >
              <span
                aria-hidden="true"
                className={`pointer-events-none absolute -inset-3 rounded-full border border-white/15 transition-transform duration-500 ${
                  activePlaying ? 'scale-105 opacity-90' : 'scale-100 opacity-45'
                }`}
              />

              <div className="relative h-44 w-44 sm:h-60 sm:w-60 overflow-hidden rounded-full border border-white/25 shadow-2xl bg-slate-900">
                {activeCover ? (
                  <img
                    src={activeCover}
                    alt={`${activeTitle} artwork`}
                    referrerPolicy="no-referrer"
                    className={`h-full w-full object-cover transition-transform duration-500 ${
                      activePlaying ? 'scale-[1.11]' : 'scale-[1.06]'
                    }`}
                  />
                ) : (
                  <div className="h-full w-full flex items-center justify-center bg-slate-900">
                    <Music2 className="h-12 w-12 text-sky-300/60" aria-hidden="true" />
                  </div>
                )}
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 rounded-full bg-gradient-to-tr from-black/25 via-transparent to-white/25"
                />
              </div>
            </div>

            <div className="mt-5 sm:mt-6 flex items-center justify-center gap-3 max-w-full">
              <div className="min-w-0">
                <h1
                  className="font-display text-xl sm:text-3xl font-semibold tracking-tight text-white line-clamp-2"
                  style={{ textWrap: 'balance' }}
                >
                  {activeTitle}
                </h1>
                <p className="mt-1 text-sm sm:text-base text-slate-300 truncate">
                  {activeArtist}
                  {!isIdle &&
                    !(
                      isVcMode &&
                      vcSession?.currentTrack &&
                      activeArtist.toLowerCase().includes('requested by')
                    ) && (
                      <>
                        <span className="mx-2 text-slate-500" aria-hidden="true">
                          ·
                        </span>
                        <span className="text-slate-400">
                          {isVcMode && vcSession?.currentTrack
                            ? `Requested by ${sanitizeDisplayText(vcSession.currentTrack.requestedBy, 'Group Member')}`
                            : currentTrack.album}
                        </span>
                      </>
                    )}
                </p>
              </div>

              {!isVcMode && !isIdle && (
                <div className="flex items-center gap-2 shrink-0">
                  {onOpenPlaylistPicker && (
                    <LiquidButton
                      type="button"
                      variant="subtle"
                      haptic="selection"
                      onClick={() => onOpenPlaylistPicker(currentTrack)}
                      aria-label={`Add ${currentTrack.title} to playlist`}
                      className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                    >
                      <ListPlus className="h-5 w-5 text-sky-200" aria-hidden="true" />
                    </LiquidButton>
                  )}
                  <LiquidButton
                    type="button"
                    variant="subtle"
                    haptic="like"
                    onClick={() => onToggleLike(currentTrack.id)}
                    aria-label={isLiked ? `Unlike ${currentTrack.title}` : `Like ${currentTrack.title}`}
                    aria-pressed={isLiked}
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <Heart
                      className={`h-5 w-5 transition-colors ${
                        isLiked ? 'fill-rose-400 text-rose-400' : 'text-slate-200'
                      }`}
                      aria-hidden="true"
                    />
                  </LiquidButton>
                </div>
              )}
            </div>

            {isIdle && (
              <div className="mt-4">
                <LiquidButton
                  type="button"
                  variant="primary"
                  haptic="selection"
                  onClick={onOpenCurrents}
                  className="h-10 px-5 rounded-full text-xs font-medium"
                >
                  Browse Home & Search Songs
                </LiquidButton>
              </div>
            )}

            {(vcControlError || streamError || autoSkipNotice) && (
              <p
                className={`mt-2 text-xs ${
                  vcControlError || streamError ? 'text-amber-200' : 'text-sky-200'
                }`}
                role={vcControlError || streamError ? 'alert' : 'status'}
              >
                {vcControlError || streamError || autoSkipNotice}
              </p>
            )}
          </div>
          )}

          {/* Acoustic Wave Scrubber + Debounced Seek Slider + Transport */}
          <div className="relative z-10 space-y-4 sm:space-y-5">
            <div>
              <div
                className="flex h-10 sm:h-12 items-end justify-between gap-[3px] sm:gap-1"
                role="group"
                aria-label="Waveform scrub controls"
              >
                {currentTrack.waveform.map((amp, idx) => {
                  const barProgress = (idx + 0.5) / currentTrack.waveform.length;
                  const isPlayed = !isIdle && barProgress <= ratio;
                  return (
                    <button
                      key={idx}
                      type="button"
                      disabled={isVcLocked || isIdle || activeDuration <= 0}
                      onClick={() => handleWaveformScrub(idx, currentTrack.waveform.length)}
                      aria-label={`Seek to ${formatDuration(Math.floor(barProgress * activeDuration))}`}
                      className="group flex-1 h-full flex items-end justify-center cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-sky-300 rounded-sm disabled:cursor-not-allowed"
                    >
                      <span
                        className="w-full rounded-full transition-opacity duration-150 group-hover:opacity-100"
                        style={{
                          height: `${Math.max(18, Math.round(amp * 100))}%`,
                          backgroundColor: isPlayed
                            ? currentTrack.palette.primary
                            : 'rgba(255, 255, 255, 0.22)',
                          opacity: isPlayed ? 0.95 : 0.72,
                        }}
                      />
                    </button>
                  );
                })}
              </div>

              <div className="mt-2.5 flex items-center gap-3">
                <span className="text-xs font-mono-tabular text-slate-300 w-10 text-left">
                  {formatDuration(displayedProgress)}
                </span>
                <input
                  type="range"
                  min={0}
                  max={Math.max(1, activeDuration)}
                  value={Math.min(Math.floor(displayedProgress), Math.max(1, activeDuration))}
                  disabled={isVcLocked || isIdle || activeDuration <= 0}
                  aria-label="Seek track position"
                  onChange={(e) => setSeekDraft(Number(e.target.value))}
                  onPointerUp={(e) => commitSeekValue(Number(e.currentTarget.value))}
                  onKeyUp={(e) => {
                    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                      commitSeekValue(Number(e.currentTarget.value));
                    }
                  }}
                  className="liquid-range flex-1 cursor-pointer disabled:opacity-50"
                />
                <span className="text-xs font-mono-tabular text-slate-400 w-10 text-right">
                  {formatDuration(activeDuration)}
                </span>
              </div>
            </div>

            {/* Transport Controls */}
            {isVcMode && vcSession ? (
              <div className="space-y-4">
                <div className="flex items-center justify-center gap-2.5 sm:gap-4">
                  <LiquidButton
                    type="button"
                    variant="glass"
                    haptic="skip"
                    disabled={isVcLocked || isVcIdle}
                    onClick={() => onVcAction('replay')}
                    aria-label="Replay VC track"
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <RotateCcw className="h-4 w-4" aria-hidden="true" />
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="primary"
                    haptic="playToggle"
                    disabled={isVcLocked || isVcIdle}
                    onClick={() => onVcAction(activePlaying ? 'pause' : 'resume')}
                    aria-label={activePlaying ? 'Pause Group VC' : 'Resume Group VC'}
                    className="h-14 w-14 min-h-[56px] min-w-[56px] aspect-square rounded-full p-0 shrink-0"
                  >
                    {activePlaying ? (
                      <Pause className="h-6 w-6 fill-slate-950" aria-hidden="true" />
                    ) : (
                      <Play className="h-6 w-6 translate-x-[1px] fill-slate-950" aria-hidden="true" />
                    )}
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="glass"
                    haptic="skip"
                    disabled={isVcLocked || isVcIdle}
                    onClick={() => onVcAction('skip')}
                    aria-label="Skip VC track"
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <SkipForward className="h-5 w-5" aria-hidden="true" />
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant={vcSession.repeatMode !== 'off' ? 'elevated' : 'ghost'}
                    haptic="toggle"
                    disabled={isVcLocked}
                    onClick={() => {
                      const nextMode =
                        vcSession.repeatMode === 'off'
                          ? 'all'
                          : vcSession.repeatMode === 'all'
                            ? 'one'
                            : 'off';
                      onVcAction('repeat', { mode: nextMode });
                    }}
                    aria-label={`VC Repeat: ${vcSession.repeatMode}`}
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    {vcSession.repeatMode === 'one' ? (
                      <Repeat1 className="h-4 w-4 text-sky-300" aria-hidden="true" />
                    ) : (
                      <Repeat
                        className={`h-4 w-4 ${
                          vcSession.repeatMode === 'all' ? 'text-sky-300' : 'text-slate-300'
                        }`}
                        aria-hidden="true"
                      />
                    )}
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="subtle"
                    haptic="heavy"
                    disabled={isVcLocked || isVcIdle}
                    onClick={() => onVcAction('stop')}
                    aria-label="Stop Group VC"
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0 text-rose-300"
                  >
                    <Square className="h-4 w-4 fill-current" aria-hidden="true" />
                  </LiquidButton>
                </div>

                <div className="flex flex-wrap items-center justify-center gap-2">
                  <LiquidButton
                    type="button"
                    variant={vcSession.autoplay ? 'elevated' : 'subtle'}
                    haptic="toggle"
                    disabled={isVcLocked}
                    onClick={() =>
                      onVcAction('autoplay', { enabled: !vcSession.autoplay })
                    }
                    aria-label={vcSession.autoplay ? 'Disable VC Autoplay' : 'Enable VC Autoplay'}
                    aria-pressed={vcSession.autoplay}
                    className={`h-9 px-4 rounded-full text-xs font-medium whitespace-nowrap ${
                      vcSession.autoplay
                        ? 'border-emerald-400/40 text-emerald-200'
                        : 'border-rose-400/35 text-rose-200'
                    }`}
                  >
                    <Sparkles
                      className={`h-3.5 w-3.5 ${
                        vcSession.autoplay ? 'text-emerald-300' : 'text-rose-300'
                      }`}
                      aria-hidden="true"
                    />
                    <span>Autoplay: {vcSession.autoplay ? 'ON' : 'OFF'}</span>
                  </LiquidButton>

                  <span className="text-xs text-slate-400 ml-1">Speed:</span>
                  {VC_SPEEDS.map((spd) => {
                    const isSpeedActive = Math.abs((vcSession.speed ?? 1) - spd) < 0.01;
                    return (
                      <button
                        key={spd}
                        type="button"
                        disabled={isVcLocked}
                        aria-pressed={isSpeedActive}
                        onClick={() => {
                          triggerHaptic('speed');
                          onVcAction('speed', { speed: spd });
                        }}
                        className={`h-8 px-3 rounded-full text-xs font-mono-tabular transition-colors cursor-pointer disabled:opacity-40 ${
                          isSpeedActive
                            ? 'bg-white text-slate-950 font-semibold'
                            : 'bg-white/10 text-slate-200 hover:bg-white/18'
                        }`}
                      >
                        {spd}x
                      </button>
                    );
                  })}
                </div>

                {/* Live Group VC Audio FX & Sleep Timer Deck (Synced with Bot) */}
                <div
                  aria-label="Live VC Audio FX and Sleep Timer"
                  className="rounded-[24px] liquid-glass-subtle p-3.5 sm:p-4 space-y-3 border border-white/10"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-sky-200">
                      <Wand2 className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
                      <span>VC Audio FX</span>
                    </div>
                    <span className="text-[11px] font-mono-tabular text-slate-300">
                      Active: {(vcSession.fxMode || 'normal').toUpperCase()}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {VC_FX_OPTIONS.map((fx) => {
                      const activeFx = (vcSession.fxMode || 'normal') === fx.id;
                      return (
                        <button
                          key={fx.id}
                          type="button"
                          disabled={isVcLocked || isVcIdle}
                          aria-pressed={activeFx}
                          aria-label={`Set VC Audio FX to ${fx.label}`}
                          onClick={() => {
                            triggerHaptic('selection');
                            onVcAction('set_fx', { fxMode: fx.id });
                          }}
                          className={`h-8 px-3 rounded-full text-xs font-medium transition-colors cursor-pointer disabled:opacity-45 whitespace-nowrap ${
                            activeFx
                              ? 'bg-white text-slate-950 shadow-sm'
                              : 'bg-white/10 text-slate-200 hover:bg-white/18'
                          }`}
                        >
                          {fx.label}
                        </button>
                      );
                    })}
                  </div>

                  <div className="pt-2.5 border-t border-white/10 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 text-xs font-medium text-indigo-200">
                        <Moon className="h-3.5 w-3.5 text-indigo-300 shrink-0" aria-hidden="true" />
                        <span>VC Sleep Timer</span>
                      </div>
                      <span className="text-[11px] font-mono-tabular text-slate-300">
                        {formatSleepBadge(vcSession.sleepTimer)}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {VC_SLEEP_OPTIONS.map((opt) => {
                        const isOffSelected = opt.spec === 'off' && !vcSession.sleepTimer;
                        const isSongsSelected =
                          opt.spec === '3songs' && vcSession.sleepTimer?.mode === 'songs';
                        const isTimeSelected =
                          vcSession.sleepTimer?.mode === 'time' &&
                          ((opt.spec === '15m' &&
                            (vcSession.sleepTimer.remainingSeconds ?? 0) <= 15 * 60 &&
                            (vcSession.sleepTimer.remainingSeconds ?? 0) > 0) ||
                            (opt.spec === '30m' &&
                              (vcSession.sleepTimer.remainingSeconds ?? 0) > 15 * 60 &&
                              (vcSession.sleepTimer.remainingSeconds ?? 0) <= 30 * 60) ||
                            (opt.spec === '1h' &&
                              (vcSession.sleepTimer.remainingSeconds ?? 0) > 30 * 60));
                        const activeSleep = isOffSelected || isSongsSelected || isTimeSelected;
                        return (
                          <button
                            key={opt.spec}
                            type="button"
                            disabled={isVcLocked || isVcIdle}
                            aria-pressed={activeSleep}
                            aria-label={`Set VC Sleep Timer to ${opt.label}`}
                            onClick={() => {
                              triggerHaptic('selection');
                              onVcAction('set_sleep', { spec: opt.spec });
                            }}
                            className={`h-8 px-3 rounded-full text-xs font-medium transition-colors cursor-pointer disabled:opacity-45 whitespace-nowrap ${
                              activeSleep
                                ? 'bg-indigo-300 text-slate-950 shadow-sm'
                                : 'bg-white/10 text-slate-200 hover:bg-white/18'
                            }`}
                          >
                            {opt.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-center gap-2.5 sm:gap-4">
                  <LiquidButton
                    type="button"
                    variant={shuffle ? 'elevated' : 'ghost'}
                    haptic="toggle"
                    onClick={onToggleShuffle}
                    aria-label={shuffle ? 'Disable shuffle' : 'Enable shuffle'}
                    aria-pressed={shuffle}
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <Shuffle
                      className={`h-4 w-4 ${shuffle ? 'text-sky-300' : 'text-slate-300'}`}
                      aria-hidden="true"
                    />
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="glass"
                    haptic="skip"
                    onClick={onPrev}
                    disabled={isIdle}
                    aria-label="Previous track"
                    className="h-12 w-12 min-h-[48px] min-w-[48px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <SkipBack className="h-5 w-5" aria-hidden="true" />
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="primary"
                    haptic="playToggle"
                    onClick={isIdle ? onOpenCurrents : onTogglePlay}
                    aria-label={
                      isIdle ? 'Browse songs' : isPlaying ? 'Pause playback' : 'Start playback'
                    }
                    className="h-14 w-14 min-h-[56px] min-w-[56px] aspect-square rounded-full p-0 shrink-0"
                  >
                    {isPlaying ? (
                      <Pause className="h-6 w-6 fill-slate-950" aria-hidden="true" />
                    ) : (
                      <Play className="h-6 w-6 translate-x-[1px] fill-slate-950" aria-hidden="true" />
                    )}
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant="glass"
                    haptic="skip"
                    onClick={onNext}
                    disabled={isIdle}
                    aria-label="Next track"
                    className="h-12 w-12 min-h-[48px] min-w-[48px] aspect-square rounded-full p-0 shrink-0"
                  >
                    <SkipForward className="h-5 w-5" aria-hidden="true" />
                  </LiquidButton>

                  <LiquidButton
                    type="button"
                    variant={repeatMode !== 'off' ? 'elevated' : 'ghost'}
                    haptic="toggle"
                    onClick={onCycleRepeat}
                    aria-label={`Repeat mode: ${repeatMode}`}
                    className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
                  >
                    {repeatMode === 'one' ? (
                      <Repeat1 className="h-4 w-4 text-sky-300" aria-hidden="true" />
                    ) : (
                      <Repeat
                        className={`h-4 w-4 ${
                          repeatMode === 'all' ? 'text-sky-300' : 'text-slate-300'
                        }`}
                        aria-hidden="true"
                      />
                    )}
                  </LiquidButton>
                </div>

                <div className="pt-1 flex flex-wrap items-center justify-center gap-2.5">
                  <LiquidButton
                    type="button"
                    variant={autoplayEnabled ? 'elevated' : 'subtle'}
                    haptic="toggle"
                    onClick={onToggleAutoplay}
                    aria-label={autoplayEnabled ? 'Disable Autoplay' : 'Enable Autoplay'}
                    aria-pressed={autoplayEnabled}
                    className={`h-9 px-4 rounded-full text-xs font-medium whitespace-nowrap ${
                      autoplayEnabled
                        ? 'border-emerald-400/40 text-emerald-200'
                        : 'border-rose-400/35 text-rose-200'
                    }`}
                  >
                    <Sparkles
                      className={`h-3.5 w-3.5 ${
                        autoplayEnabled ? 'text-emerald-300' : 'text-rose-300'
                      }`}
                      aria-hidden="true"
                    />
                    <span>Autoplay: {autoplayEnabled ? 'ON' : 'OFF'}</span>
                  </LiquidButton>

                  <SegmentedGlass
                    groupId="spatial-profile-pill"
                    ariaLabel="Acoustic profile"
                    options={SPATIAL_OPTIONS}
                    value={spatialProfile}
                    onChange={onChangeSpatial}
                  />
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Right / Secondary Column: VC Search + Queue OR Personal Flowing Queue */}
        <aside
          aria-label="Up Next Queue"
          className="lg:col-span-5 liquid-glass rounded-[32px] p-5 sm:p-7 flex flex-col justify-between gap-4"
        >
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-4 pb-3 border-b border-white/10">
              <div className="min-w-0">
                <h2 className="font-display text-lg font-semibold text-white">
                  {isVcMode ? 'Group VC Queue' : 'Flowing Queue'}
                </h2>
                <p className="text-xs text-slate-400 font-mono-tabular mt-0.5">
                  {isVcMode && vcSession
                    ? `${vcSession.queue.length} queued · Autoplay ${vcSession.autoplay ? 'On' : 'Off'}`
                    : `${queue.length} ${queue.length === 1 ? 'track' : 'tracks'} in stream`}
                </p>
                {isVcMode && vcSession && vcAccess?.userName && (() => {
                  const me = vcAccess.userName.trim().toLowerCase();
                  const myIdx = vcSession.queue.findIndex(
                    (q) => (q.requestedBy || '').trim().toLowerCase() === me
                  );
                  if (myIdx < 0) return null;
                  return (
                    <p className="text-xs text-sky-300 mt-1">
                      {myIdx === 0
                        ? 'Your song is next up (#1 in queue)'
                        : `Your next song is #${myIdx + 1} (${myIdx} ${myIdx === 1 ? 'song' : 'songs'} ahead)`}
                    </p>
                  );
                })()}
              </div>
              <LiquidButton
                type="button"
                variant="subtle"
                onClick={onOpenCurrents}
                className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
              >
                <ListMusic className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{isVcMode ? 'Search Songs' : 'Browse Home'}</span>
              </LiquidButton>
            </div>

            {/* Inline Search Songs / Play via Link for Group VC */}
            {isVcMode && vcSession && (
              <div className="space-y-2.5">
                {onChangeVcStreamType && (
                  <div
                    role="group"
                    aria-label="Stage Group VC stream format"
                    className="flex items-center gap-1.5 p-1 rounded-full liquid-glass-subtle"
                  >
                    <button
                      type="button"
                      disabled={!canQueueInVc}
                      aria-pressed={!isVideoRequestMode}
                      onClick={() => onChangeVcStreamType('audio')}
                      className={`flex-1 min-h-[34px] px-3 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center justify-center gap-1.5 whitespace-nowrap disabled:opacity-50 ${
                        !isVideoRequestMode
                          ? 'bg-white text-slate-950 shadow-sm'
                          : 'text-slate-300 hover:text-white hover:bg-white/[0.06]'
                      }`}
                    >
                      <Music2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>Audio</span>
                    </button>
                    <button
                      type="button"
                      disabled={!canQueueInVc}
                      aria-pressed={isVideoRequestMode}
                      onClick={() => onChangeVcStreamType('video')}
                      className={`flex-1 min-h-[34px] px-3 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center justify-center gap-1.5 whitespace-nowrap disabled:opacity-50 ${
                        isVideoRequestMode
                          ? 'bg-sky-400 text-slate-950 shadow-sm'
                          : 'text-slate-300 hover:text-white hover:bg-white/[0.06]'
                      }`}
                    >
                      <Video className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>Video (/vplay)</span>
                    </button>
                  </div>
                )}

                <form onSubmit={handleVcSearchSubmit} className="flex items-center gap-2">
                  <div className="relative flex-1">
                    <Search
                      className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400"
                      aria-hidden="true"
                    />
                    <input
                      type="search"
                      disabled={!canQueueInVc}
                      value={vcQuery}
                      onChange={(e) => setVcQuery(e.target.value)}
                      placeholder={
                        isVideoRequestMode
                          ? 'Search video song or paste YouTube link...'
                          : 'Add song to queue or paste YouTube link...'
                      }
                      aria-label="Search song or paste link for Group VC"
                      className="w-full h-10 pl-9 pr-3.5 rounded-full bg-black/40 border border-white/15 text-xs text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-300/80 disabled:opacity-50"
                    />
                  </div>
                  <LiquidButton
                    type="submit"
                    variant="primary"
                    disabled={!canQueueInVc || !vcQuery.trim() || vcSearching}
                    className="h-10 px-4 rounded-full text-xs whitespace-nowrap shrink-0"
                  >
                    {vcSearching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Find'}
                  </LiquidButton>
                </form>

                {vcSearchError && (
                  <p className="text-xs text-amber-200 px-1">{vcSearchError}</p>
                )}

                {vcSearchResults.length > 0 && (
                  <div className="rounded-[24px] bg-black/35 border border-white/12 p-2 space-y-2 max-h-64 overflow-y-auto">
                    {vcSearchResults.map((track) => (
                      <div
                        key={track.id}
                        className="glass-row rounded-xl p-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <img
                            src={track.coverUrl}
                            alt=""
                            referrerPolicy="no-referrer"
                            className="h-9 w-9 rounded-lg object-cover border border-white/10 shrink-0"
                          />
                          <div className="min-w-0">
                            <p className="text-xs font-medium text-white truncate">{track.title}</p>
                            <p className="text-[11px] text-slate-400 truncate">
                              {track.artist} · {formatDuration(track.duration)}
                            </p>
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            onClick={() => dispatchVcTrack(track, 'enqueue', vcStreamType)}
                            aria-label={
                              isVideoRequestMode
                                ? `Queue ${track.title} as Video in Group VC`
                                : `Queue ${track.title} in Group VC`
                            }
                            className="flex-1 sm:flex-none min-h-[34px] px-3 rounded-full bg-white text-slate-950 text-[11px] font-semibold cursor-pointer whitespace-nowrap flex items-center justify-center gap-1"
                          >
                            {isVideoRequestMode && (
                              <Video className="h-3 w-3 shrink-0" aria-hidden="true" />
                            )}
                            <span>{isVideoRequestMode ? 'Queue Video' : 'Queue'}</span>
                          </button>
                          {isAdminVerified && (
                            <button
                              type="button"
                              onClick={() => dispatchVcTrack(track, 'play', vcStreamType)}
                              aria-label={
                                isVideoRequestMode
                                  ? `Play ${track.title} as Video now in Group VC`
                                  : `Play ${track.title} now in Group VC`
                              }
                              className="flex-1 sm:flex-none min-h-[34px] px-3 rounded-full bg-sky-400/20 hover:bg-sky-400/30 border border-sky-300/25 text-[11px] font-medium text-sky-100 cursor-pointer whitespace-nowrap flex items-center justify-center gap-1"
                            >
                              {isVideoRequestMode && (
                                <Video className="h-3 w-3 shrink-0" aria-hidden="true" />
                              )}
                              <span>{isVideoRequestMode ? 'Play Video' : 'Play'}</span>
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {isVcMode && vcSession ? (
              vcSession.queue.length === 0 ? (
                <div className="py-12 text-center space-y-2">
                  <p className="text-sm text-slate-300">No upcoming tracks in Group VC queue.</p>
                  <p className="text-xs text-slate-400">
                    Use the search bar above or type <code className="text-sky-200">/play</code> /{' '}
                    <code className="text-sky-200">/vplay</code> in group chat.
                  </p>
                </div>
              ) : (
                (() => {
                  const seenVidCounts = new Map<string, number>();
                  const vcQueueItems: QueueDisplayItem[] = vcSession.queue.map((item, idx) => {
                    const count = seenVidCounts.get(item.vidid) ?? 0;
                    seenVidCounts.set(item.vidid, count + 1);
                    const isMine = Boolean(
                      vcAccess?.userName &&
                        item.requestedBy &&
                        item.requestedBy.trim().toLowerCase() ===
                          vcAccess.userName.trim().toLowerCase()
                    );
                    const isVideoItem = item.streamType === 'video';
                    const isPreparing = Boolean(item.pending || item.downloading);
                    const cleanItemTitle = sanitizeDisplayText(item.title, 'Untitled Track');
                    const cleanItemArtist = sanitizeDisplayText(item.artist, 'YouTube Audio');
                    const cleanRequester = sanitizeDisplayText(item.requestedBy, '');
                    const subLabel = cleanItemArtist.toLowerCase().includes('requested by')
                      ? cleanItemArtist
                      : cleanRequester
                        ? `Requested by ${cleanRequester}`
                        : cleanItemArtist;
                    const waitLabel =
                      idx === 0
                        ? 'Next up'
                        : `${idx} ${idx === 1 ? 'song' : 'songs'} ahead`;
                    const statusLine = [
                      isMine ? 'Your song' : null,
                      isVideoItem ? 'Video' : null,
                      isPreparing ? 'Preparing…' : null,
                      waitLabel,
                    ]
                      .filter(Boolean)
                      .join(' · ');

                    return {
                      key: `${item.vidid}#${count}`,
                      title: cleanItemTitle,
                      subtitle: `${subLabel} · ${formatDuration(item.duration)}`,
                      statusLine,
                      coverUrl: item.coverUrl,
                      isMine,
                      isVideo: isVideoItem,
                      isPreparing,
                      indexLabelPrefix: '#',
                      padIndex: false,
                    };
                  });

                  return (
                    <DraggableQueueList
                      items={vcQueueItems}
                      canReorder={!isVcLocked && isAdminVerified}
                      canSelect={!isVcLocked}
                      canRemove={!isVcLocked && isAdminVerified}
                      maxHeightClass="max-h-[380px]"
                      listTestId="vc-queue-list"
                      onSelectItem={(idx) => {
                        const target = vcSession.queue[idx];
                        if (!target) return;
                        onVcAction('jump_queue', { index: idx, vidid: target.vidid });
                      }}
                      onRemoveItem={(idx) => {
                        const target = vcSession.queue[idx];
                        if (!target) return;
                        onVcAction('remove_queue', { index: idx, vidid: target.vidid });
                      }}
                      onReorder={(fromIndex, toIndex) => {
                        onVcAction('reorder_queue', { fromIndex, toIndex });
                      }}
                    />
                  );
                })()
              )
            ) : queue.length === 0 ? (
              <div className="py-12 text-center space-y-3">
                <p className="text-sm text-slate-300">Your queue is ready for songs.</p>
                <LiquidButton
                  type="button"
                  variant="primary"
                  onClick={onOpenCurrents}
                  className="h-10 px-5 rounded-full text-xs"
                >
                  Open Home Feed
                </LiquidButton>
              </div>
            ) : (
              <DraggableQueueList
                items={queue.map((track) => ({
                  key: track.id,
                  title: track.title,
                  subtitle: `${track.artist} · ${formatDuration(track.duration)}`,
                  coverUrl: track.coverUrl,
                  isCurrent: track.id === currentTrack.id,
                  indexLabelPrefix: '',
                  padIndex: true,
                }))}
                canReorder={Boolean(onReorderQueue) && queue.length > 1}
                canSelect={true}
                canRemove={queue.length > 1}
                maxHeightClass="max-h-[420px]"
                listTestId="personal-queue-list"
                onSelectItem={(idx) => {
                  const track = queue[idx];
                  if (track) onPlayTrack(track.id);
                }}
                onRemoveItem={(idx) => {
                  const track = queue[idx];
                  if (track) onRemoveFromQueue(track.id);
                }}
                onReorder={(fromIndex, toIndex) => {
                  onReorderQueue?.(fromIndex, toIndex);
                }}
              />
            )}
          </div>

          <div className="pt-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-400">
            <span>{isVcMode ? 'Synced Telegram Group' : 'Active sound profile'}</span>
            <span className="text-slate-200 font-medium truncate max-w-[180px]">
              {isVcMode && vcSession
                ? `${vcSession.groupTitle} · Repeat ${vcSession.repeatMode}`
                : `${spatialProfile} · EQ ${eqPreset}`}
            </span>
          </div>
        </aside>
      </div>
    </div>
  );
}
