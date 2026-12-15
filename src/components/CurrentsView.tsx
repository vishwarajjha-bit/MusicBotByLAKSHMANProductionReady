import {
  Heart,
  Link2,
  ListMusic,
  ListPlus,
  Loader2,
  Music2,
  Pause,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Search,
  ShieldCheck,
  Users,
  Video,
  X,
} from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import type {
  GroupVcAccess,
  GroupVcSession,
  HomeSection,
  Track,
  VcStreamType,
} from '../types/music';
import { formatDuration } from '../utils/playerLogic';
import { LiquidButton } from './LiquidSurface';

interface CurrentsViewProps {
  homeSections: HomeSection[];
  homeLoading: boolean;
  tracks: Track[];
  remoteTracks: Track[];
  remoteSource: string | null;
  remoteSearching: boolean;
  remoteError: string | null;
  searchQuery: string;
  currentTrack: Track;
  isPlaying: boolean;
  likedIds: string[];
  queueIds: string[];
  canSendToVc: boolean;
  canForcePlayInVc: boolean;
  vcGroupTitle?: string;
  vcSession?: GroupVcSession | null;
  vcAccess?: GroupVcAccess | null;
  isVcMode?: boolean;
  vcConnecting?: boolean;
  vcControlError?: string | null;
  vcDispatchingTrackId?: string | null;
  vcStreamType?: VcStreamType;
  hasConnectedVcSession?: boolean;
  onChangeVcStreamType?: (mode: VcStreamType) => void;
  onSearchChange: (q: string) => void;
  onSearchRemote: (q: string) => void;
  onRefreshHome: () => void;
  onPlayTrack: (trackId: string) => void;
  onPlayRemoteTrack: (track: Track) => void;
  onEnqueueToVc: (track: Track, streamType?: VcStreamType) => void;
  onPlayNowInVc: (track: Track, streamType?: VcStreamType) => void;
  onRetryVcConnect?: () => void;
  onReconnectVc?: () => void;
  onTogglePlay: () => void;
  onAddToQueue: (track: Track) => void;
  onToggleLike: (trackId: string) => void;
  onOpenPlaylistPicker?: (track: Track) => void;
  onOpenStage: () => void;
}

const HOME_FILTER_CHIPS: Array<{ id: string; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'recent-hits', label: 'New 2025–26' },
  { id: 'love-romance', label: 'Love & Romance' },
  { id: 'trending', label: 'Trending' },
  { id: 'bollywood-lofi', label: 'Chill & Lo-Fi' },
  { id: 'punjabi-drive', label: 'Midnight Drive' },
  { id: 'party-energy', label: 'Party' },
  { id: 'global-hits', label: 'Global' },
];

function TrackThumbnail({ src, alt }: { src: string; alt: string }) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    return (
      <div className="h-full w-full bg-gradient-to-br from-slate-800 via-slate-900 to-slate-950 flex items-center justify-center">
        <Music2 className="h-7 w-7 text-sky-300/60" aria-hidden="true" />
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      referrerPolicy="no-referrer"
      loading="lazy"
      onError={() => setFailed(true)}
      className="h-full w-full object-cover"
    />
  );
}

export function CurrentsView({
  homeSections,
  homeLoading,
  remoteTracks,
  remoteSource,
  remoteSearching,
  remoteError,
  searchQuery,
  currentTrack,
  isPlaying,
  likedIds,
  queueIds,
  canSendToVc,
  canForcePlayInVc,
  vcGroupTitle,
  vcSession,
  vcAccess,
  isVcMode,
  vcConnecting,
  vcControlError,
  vcDispatchingTrackId,
  vcStreamType = 'audio',
  hasConnectedVcSession,
  onChangeVcStreamType,
  onSearchChange,
  onSearchRemote,
  onRefreshHome,
  onPlayRemoteTrack,
  onEnqueueToVc,
  onPlayNowInVc,
  onRetryVcConnect,
  onReconnectVc,
  onTogglePlay,
  onAddToQueue,
  onToggleLike,
  onOpenPlaylistPicker,
  onOpenStage,
}: CurrentsViewProps) {
  const [activeCategory, setActiveCategory] = useState<string>('all');
  const isIdle = currentTrack.id === 'idle';
  const isVideoStreamMode = vcStreamType === 'video';
  const looksLikeUrl = /^https?:\/\//i.test(searchQuery.trim());
  const searchResultsRef = useRef<HTMLElement | null>(null);
  const prevSearchingRef = useRef<boolean>(false);

  useEffect(() => {
    if (prevSearchingRef.current && !remoteSearching && remoteTracks.length > 0) {
      searchResultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    prevSearchingRef.current = remoteSearching;
  }, [remoteSearching, remoteTracks.length]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (searchQuery.trim()) {
      onSearchRemote(searchQuery);
    }
  };

  const hasPopulatedSections = homeSections.some((s) => s.tracks.length > 0);
  const filteredHomeSections =
    activeCategory === 'all'
      ? homeSections
      : homeSections.filter((s) => s.id === activeCategory);
  const visibleHomeSections =
    filteredHomeSections.some((s) => s.tracks.length > 0) ? filteredHomeSections : homeSections;
  const vcQueueCount = vcSession?.queue?.length ?? 0;

  return (
    <div className="space-y-6 sm:space-y-8">
      {/* Live Group VC Connection Strip when opened from Group Chat */}
      {isVcMode && (vcSession || vcConnecting || vcControlError) && (
        <section
          aria-label="Connected Group Voice Chat"
          className="liquid-glass rounded-[28px] p-4 sm:px-5 space-y-2.5 border border-sky-300/20"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="min-w-0 space-y-1">
              {vcSession ? (
                <>
                  <div className="flex items-center gap-2 text-xs font-mono-tabular text-sky-200">
                    {canForcePlayInVc ? (
                      <ShieldCheck
                        className="h-3.5 w-3.5 text-emerald-300 shrink-0"
                        aria-hidden="true"
                      />
                    ) : (
                      <Users className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
                    )}
                    <span className="truncate">
                      {canForcePlayInVc
                        ? `Group Admin · Queue & Play${vcAccess?.userName ? ` (${vcAccess.userName})` : ''}`
                        : 'Group Member · Queue & Live Order'}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-white truncate flex items-center gap-2">
                    <Radio className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
                    <span className="truncate">{vcSession.groupTitle}</span>
                    <span className="text-xs font-normal text-slate-400 truncate">
                      ·{' '}
                      {vcSession.currentTrack
                        ? `Playing: ${vcSession.currentTrack.title}`
                        : 'VC Idle — pick a song below'}
                    </span>
                  </p>
                </>
              ) : vcConnecting ? (
                <div className="flex items-center gap-2.5 text-sm text-sky-100">
                  <Loader2 className="h-4 w-4 animate-spin text-sky-300 shrink-0" aria-hidden="true" />
                  <span className="truncate">
                    Connecting to Group Voice Chat… you can search songs right now
                  </span>
                </div>
              ) : (
                <div className="flex items-center gap-2 text-sm text-amber-200">
                  <Radio className="h-4 w-4 text-amber-300 shrink-0" aria-hidden="true" />
                  <span>Group Voice Chat connection needs attention</span>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto shrink-0">
              {vcSession && (
                <LiquidButton
                  type="button"
                  variant="subtle"
                  onClick={onOpenStage}
                  className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                >
                  <ListMusic className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                  <span>View Queue ({vcQueueCount})</span>
                </LiquidButton>
              )}
              {vcControlError && onRetryVcConnect && (
                <LiquidButton
                  type="button"
                  variant="subtle"
                  onClick={onRetryVcConnect}
                  disabled={vcConnecting}
                  className="h-10 px-3.5 rounded-full text-xs font-medium whitespace-nowrap"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${vcConnecting ? 'animate-spin' : ''}`}
                    aria-hidden="true"
                  />
                  <span>Retry</span>
                </LiquidButton>
              )}
            </div>
          </div>

          {vcControlError && (
            <p
              role="alert"
              className="rounded-xl bg-amber-500/12 border border-amber-300/25 px-3 py-2 text-xs text-amber-100"
            >
              {vcControlError}
            </p>
          )}
        </section>
      )}

      {/* Reconnect Strip when user exited to Personal Home from a Group VC */}
      {!isVcMode && hasConnectedVcSession && onReconnectVc && (
        <div className="liquid-glass-subtle rounded-full px-5 py-2.5 flex items-center justify-between gap-3">
          <p className="text-xs text-slate-300 truncate">
            Personal listening mode · Group Voice Chat session is still available
          </p>
          <LiquidButton
            type="button"
            variant="subtle"
            onClick={onReconnectVc}
            className="h-9 px-3.5 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
          >
            <Radio className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
            <span>Back to Group VC</span>
          </LiquidButton>
        </div>
      )}

      {/* Compact Active Stream Strip when a real personal song is loaded */}
      {!isVcMode && !isIdle && (
        <div className="liquid-glass-subtle rounded-full p-2.5 pl-3 sm:px-4 flex items-center justify-between gap-4">
          <button
            type="button"
            onClick={onOpenStage}
            className="flex items-center gap-3 min-w-0 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 rounded-full"
          >
            <div className="h-10 w-10 rounded-full overflow-hidden border border-white/25 shrink-0">
              <TrackThumbnail src={currentTrack.coverUrl} alt="" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-medium text-white truncate">{currentTrack.title}</p>
              <p className="text-xs text-slate-400 truncate">
                {currentTrack.artist} · {isPlaying ? 'Playing' : 'Paused'}
              </p>
            </div>
          </button>

          <LiquidButton
            type="button"
            variant="glass"
            onClick={onTogglePlay}
            aria-label={isPlaying ? `Pause ${currentTrack.title}` : `Play ${currentTrack.title}`}
            className="h-11 w-11 min-h-[44px] min-w-[44px] aspect-square rounded-full p-0 shrink-0"
          >
            {isPlaying ? (
              <Pause className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Play className="h-4 w-4 translate-x-[1px]" aria-hidden="true" />
            )}
          </LiquidButton>
        </div>
      )}

      {/* Search Songs or Paste Link Hero Bar */}
      <section aria-label="Search or play via link" className="liquid-glass rounded-[32px] p-5 sm:p-7 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-semibold tracking-tight text-white">
              Listen & Stream
            </h1>
            <p className="text-sm text-slate-300/85 mt-0.5">
              {canSendToVc
                ? isVideoStreamMode
                  ? canForcePlayInVc
                    ? `Connected to ${vcGroupTitle || 'Group VC'} · Video mode (/vplay) — Queue or Play songs as Video`
                    : `Connected to ${vcGroupTitle || 'Group VC'} · Video mode (/vplay) — Search any song to queue as Video`
                  : canForcePlayInVc
                    ? `Connected to ${vcGroupTitle || 'Group VC'} · Queue any song or Play immediately (Admin)`
                    : `Connected to ${vcGroupTitle || 'Group VC'} · Search any song and tap Queue to add it to the group queue`
                : 'Search any song by name or paste a YouTube link to play instantly'}
            </p>
          </div>
          <LiquidButton
            type="button"
            variant="subtle"
            onClick={onRefreshHome}
            disabled={homeLoading}
            className="h-9 px-3.5 rounded-full text-xs whitespace-nowrap self-start sm:self-auto"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${homeLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Refresh Feed</span>
          </LiquidButton>
        </div>

        {/* Audio / Video Format Switcher for Group VC (/play vs /vplay) */}
        {canSendToVc && onChangeVcStreamType && (
          <div
            role="group"
            aria-label="Group VC playback format"
            className="flex items-center gap-1.5 p-1 rounded-full liquid-glass-subtle w-full sm:w-fit"
          >
            <button
              type="button"
              aria-pressed={!isVideoStreamMode}
              onClick={() => onChangeVcStreamType('audio')}
              className={`flex-1 sm:flex-none min-h-[38px] px-4 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center justify-center gap-1.5 whitespace-nowrap ${
                !isVideoStreamMode
                  ? 'bg-white text-slate-950 shadow-sm'
                  : 'text-slate-300 hover:text-white hover:bg-white/[0.06]'
              }`}
            >
              <Music2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>Audio VC</span>
            </button>
            <button
              type="button"
              aria-pressed={isVideoStreamMode}
              onClick={() => onChangeVcStreamType('video')}
              className={`flex-1 sm:flex-none min-h-[38px] px-4 rounded-full text-xs font-medium transition-all cursor-pointer flex items-center justify-center gap-1.5 whitespace-nowrap ${
                isVideoStreamMode
                  ? 'bg-sky-400 text-slate-950 shadow-sm'
                  : 'text-slate-300 hover:text-white hover:bg-white/[0.06]'
              }`}
            >
              <Video className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>Video VC (/vplay)</span>
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          <div className="relative flex-1">
            {looksLikeUrl ? (
              <Link2
                className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-sky-300"
                aria-hidden="true"
              />
            ) : (
              <Search
                className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400"
                aria-hidden="true"
              />
            )}
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search any song or paste YouTube link..."
              aria-label="Search songs or paste YouTube link"
              className="w-full h-12 pl-11 pr-10 rounded-full bg-black/40 border border-white/15 text-sm text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-300/80"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => onSearchChange('')}
                aria-label="Clear search query"
                className="absolute right-2 top-1/2 -translate-y-1/2 min-h-[36px] min-w-[36px] flex items-center justify-center rounded-full text-slate-400 hover:text-white cursor-pointer"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>

          <LiquidButton
            type="submit"
            variant={searchQuery.trim() ? 'primary' : 'subtle'}
            disabled={!searchQuery.trim() || remoteSearching}
            className="h-12 px-6 rounded-full text-sm font-medium whitespace-nowrap shrink-0"
          >
            {remoteSearching ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                <span>Searching...</span>
              </>
            ) : (
              <span>{looksLikeUrl ? 'Load Link' : 'Search Songs'}</span>
            )}
          </LiquidButton>
        </form>

        <div className="flex items-center justify-between gap-3 pt-3 border-t border-white/[0.08] text-xs text-slate-400">
          <span className="hidden sm:inline text-slate-400/90">
            Ondine Audio & Group VC Player
          </span>
          <span className="text-slate-400">
            Developed by{' '}
            <span className="font-display font-medium text-slate-100 tracking-tight">
              Lakshman Sharma
            </span>
          </span>
        </div>
      </section>

      {/* Search / Direct Link Results */}
      {(remoteTracks.length > 0 || remoteError || remoteSearching) && (
        <section
          ref={searchResultsRef}
          aria-label="Search Results"
          className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-3"
        >
          <div className="flex items-center justify-between gap-2 px-1 pb-2 border-b border-white/10">
            <h2 className="font-display text-base sm:text-lg font-semibold text-white">
              Search & Link Results
            </h2>
            <span className="text-xs font-mono-tabular text-sky-200/85 truncate">
              {remoteSearching
                ? 'Searching...'
                : remoteTracks.length > 0
                  ? `${remoteTracks.length} ${remoteTracks.length === 1 ? 'track' : 'tracks'}`
                  : 'No matches'}
            </span>
          </div>

          {remoteError && (
            <p className="px-1 py-2 text-xs text-amber-200" role="status">
              {remoteError}
            </p>
          )}

          <div className="space-y-2.5">
            {remoteTracks.map((track) => {
              const isCurrent = track.id === currentTrack.id;
              const isLiked = likedIds.includes(track.id);
              const inQueue = queueIds.includes(track.id);
              const isDispatching = vcDispatchingTrackId === track.id;

              return (
                <div
                  key={track.id}
                  className={`glass-row rounded-2xl p-2.5 sm:p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-3 ${
                    isCurrent ? 'bg-white/[0.11] border-white/25' : ''
                  }`}
                >
                  <button
                    type="button"
                    disabled={Boolean(vcDispatchingTrackId)}
                    onClick={() =>
                      canSendToVc ? onEnqueueToVc(track) : onPlayRemoteTrack(track)
                    }
                    aria-label={
                      canSendToVc
                        ? `Add ${track.title} to Group VC queue`
                        : `Play ${track.title} by ${track.artist}`
                    }
                    className="flex flex-1 min-w-0 items-center gap-3 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 rounded-xl disabled:opacity-60"
                  >
                    <div className="h-12 w-12 shrink-0 overflow-hidden rounded-xl border border-white/15 bg-slate-900">
                      <TrackThumbnail src={track.coverUrl} alt="" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p
                        className={`text-sm font-medium truncate ${
                          isCurrent ? 'text-sky-200' : 'text-white'
                        }`}
                      >
                        {track.title}
                      </p>
                      <p className="text-xs text-slate-400 truncate">
                        {track.artist}
                        <span className="mx-1.5" aria-hidden="true">
                          ·
                        </span>
                        <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                      </p>
                    </div>
                  </button>

                  <div className="flex items-center gap-2 sm:gap-1.5 shrink-0">
                    {canSendToVc ? (
                      <>
                        <LiquidButton
                          type="button"
                          variant="primary"
                          disabled={Boolean(vcDispatchingTrackId)}
                          onClick={() => onEnqueueToVc(track, vcStreamType)}
                          aria-label={
                            isVideoStreamMode
                              ? `Queue ${track.title} as Video in Group VC`
                              : `Queue ${track.title} in Group VC`
                          }
                          className="flex-1 sm:flex-none min-h-[40px] px-4 rounded-full text-xs font-medium whitespace-nowrap"
                        >
                          {isDispatching ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                          ) : isVideoStreamMode ? (
                            <Video className="h-3.5 w-3.5" aria-hidden="true" />
                          ) : (
                            <ListPlus className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>
                            {isDispatching
                              ? 'Sending...'
                              : isVideoStreamMode
                                ? 'Queue Video'
                                : 'Queue'}
                          </span>
                        </LiquidButton>
                        {canForcePlayInVc && (
                          <LiquidButton
                            type="button"
                            variant="subtle"
                            disabled={Boolean(vcDispatchingTrackId)}
                            onClick={() => onPlayNowInVc(track, vcStreamType)}
                            aria-label={
                              isVideoStreamMode
                                ? `Play ${track.title} as Video now in Group VC`
                                : `Play ${track.title} now in Group VC`
                            }
                            className="flex-1 sm:flex-none min-h-[40px] px-4 rounded-full text-xs font-medium whitespace-nowrap"
                          >
                            {isDispatching ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-300" aria-hidden="true" />
                            ) : isVideoStreamMode ? (
                              <Video className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                            ) : (
                              <Play className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                            )}
                            <span>{isVideoStreamMode ? 'Play Video' : 'Play'}</span>
                          </LiquidButton>
                        )}
                      </>
                    ) : (
                      <>
                        <LiquidButton
                          type="button"
                          variant="ghost"
                          onClick={() => {
                            onAddToQueue(track);
                          }}
                          disabled={inQueue}
                          aria-label={
                            inQueue
                              ? `${track.title} already queued`
                              : `Add ${track.title} to queue`
                          }
                          className="min-h-[40px] min-w-[40px] px-3 rounded-full text-xs whitespace-nowrap"
                        >
                          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                          <span className="hidden sm:inline">{inQueue ? 'Queued' : 'Queue'}</span>
                        </LiquidButton>
                        {onOpenPlaylistPicker && (
                          <LiquidButton
                            type="button"
                            variant="ghost"
                            onClick={() => onOpenPlaylistPicker(track)}
                            aria-label={`Add ${track.title} to playlist`}
                            className="min-h-[40px] min-w-[40px] rounded-full"
                          >
                            <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                          </LiquidButton>
                        )}
                        <LiquidButton
                          type="button"
                          variant="ghost"
                          onClick={() => onToggleLike(track.id)}
                          aria-label={isLiked ? `Unlike ${track.title}` : `Like ${track.title}`}
                          aria-pressed={isLiked}
                          className="min-h-[40px] min-w-[40px] rounded-full"
                        >
                          <Heart
                            className={`h-4 w-4 ${
                              isLiked ? 'fill-rose-400 text-rose-400' : 'text-slate-300'
                            }`}
                            aria-hidden="true"
                          />
                        </LiquidButton>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Category Quick-Filter Bar for Full Streaming Discovery */}
      <nav
        aria-label="Music discovery categories"
        className="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar"
      >
        {HOME_FILTER_CHIPS.map((chip) => {
          const selected = activeCategory === chip.id;
          return (
            <button
              key={chip.id}
              type="button"
              aria-pressed={selected}
              onClick={() => setActiveCategory(chip.id)}
              className={`min-h-[38px] px-4 rounded-full text-xs font-medium whitespace-nowrap shrink-0 transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                selected
                  ? 'bg-white text-slate-950 shadow-sm'
                  : 'liquid-glass-subtle text-slate-200 hover:text-white hover:bg-white/[0.12]'
              }`}
            >
              {chip.label}
            </button>
          );
        })}
      </nav>

      {/* Spotify-Style Thumbnail Grid Rows */}
      {homeLoading && !hasPopulatedSections ? (
        <section aria-label="Loading Home Feed" className="space-y-6">
          {[1, 2].map((row) => (
            <div key={row} className="space-y-3">
              <div className="h-6 w-44 rounded-lg bg-white/10 animate-pulse" />
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
                {[1, 2, 3, 4].map((card) => (
                  <div
                    key={card}
                    className="rounded-2xl bg-white/[0.04] border border-white/10 p-3 space-y-3 animate-pulse"
                  >
                    <div className="aspect-square rounded-xl bg-white/10" />
                    <div className="h-4 w-3/4 rounded bg-white/10" />
                    <div className="h-3 w-1/2 rounded bg-white/10" />
                  </div>
                ))}
              </div>
            </div>
          ))}
        </section>
      ) : hasPopulatedSections ? (
        <div className="space-y-8">
          {visibleHomeSections.map((section) => {
            if (section.tracks.length === 0) return null;
            return (
              <section key={section.id} aria-label={section.title} className="space-y-3.5">
                <div className="flex items-baseline justify-between gap-4 px-1">
                  <div>
                    <h2 className="font-display text-lg sm:text-xl font-semibold text-white">
                      {section.title}
                    </h2>
                    <p className="text-xs text-slate-400">{section.subtitle}</p>
                  </div>
                  <span className="text-xs font-mono-tabular text-slate-400 shrink-0">
                    {section.tracks.length} tracks
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3.5 sm:gap-4">
                  {section.tracks.map((track) => {
                    const isCurrent = track.id === currentTrack.id;
                    const isLiked = likedIds.includes(track.id);

                    return (
                      <article
                        key={track.id}
                        className={`glass-row group rounded-[26px] p-2.5 sm:p-3 flex flex-col justify-between gap-2.5 ${
                          isCurrent ? 'bg-white/[0.11] border-sky-300/40' : ''
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() =>
                            canSendToVc ? onEnqueueToVc(track) : onPlayRemoteTrack(track)
                          }
                          aria-label={
                            canSendToVc
                              ? `Add ${track.title} to Group VC queue`
                              : `Play ${track.title} by ${track.artist}`
                          }
                          className="text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 rounded-[18px] space-y-2.5"
                        >
                          <div className="relative aspect-square w-full overflow-hidden rounded-[18px] border border-white/12 bg-slate-900">
                            <TrackThumbnail src={track.coverUrl} alt={`${track.title} artwork`} />
                            <div
                              aria-hidden="true"
                              className="hidden sm:flex absolute bottom-2 right-2 h-9 w-9 rounded-full bg-white text-slate-950 shadow-lg items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity"
                            >
                              {isCurrent && isPlaying ? (
                                <Pause className="h-4 w-4 fill-slate-950" />
                              ) : (
                                <Play className="h-4 w-4 translate-x-[1px] fill-slate-950" />
                              )}
                            </div>
                          </div>

                          <div className="min-w-0 space-y-0.5">
                            <p
                              className={`text-sm font-medium line-clamp-1 ${
                                isCurrent ? 'text-sky-200' : 'text-white'
                              }`}
                            >
                              {track.title}
                            </p>
                            <p className="text-xs text-slate-400 truncate">
                              {track.artist}
                              <span className="mx-1" aria-hidden="true">
                                ·
                              </span>
                              <span className="font-mono-tabular">
                                {formatDuration(track.duration)}
                              </span>
                            </p>
                          </div>
                        </button>

                        <div className="flex items-center justify-between gap-1.5 pt-1 border-t border-white/[0.08]">
                          {canSendToVc ? (
                            <div className="flex flex-1 items-center gap-1.5 min-w-0">
                              <button
                                type="button"
                                onClick={() => onEnqueueToVc(track, vcStreamType)}
                                aria-label={
                                  isVideoStreamMode
                                    ? `Queue ${track.title} as Video in Group VC`
                                    : `Queue ${track.title} in Group VC`
                                }
                                className="flex-1 min-h-[36px] px-2.5 rounded-full bg-white/10 hover:bg-white/20 text-xs font-medium text-white cursor-pointer flex items-center justify-center gap-1 whitespace-nowrap"
                              >
                                {isVideoStreamMode ? (
                                  <Video className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
                                ) : (
                                  <ListPlus className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
                                )}
                                <span>{isVideoStreamMode ? 'Q Video' : 'Queue'}</span>
                              </button>
                              {canForcePlayInVc && (
                                <button
                                  type="button"
                                  onClick={() => onPlayNowInVc(track, vcStreamType)}
                                  aria-label={
                                    isVideoStreamMode
                                      ? `Play ${track.title} as Video now in Group VC`
                                      : `Play ${track.title} now in Group VC`
                                  }
                                  className="flex-1 min-h-[36px] px-2.5 rounded-full bg-sky-400/20 hover:bg-sky-400/30 border border-sky-300/25 text-xs font-medium text-sky-100 cursor-pointer flex items-center justify-center gap-1 whitespace-nowrap"
                                >
                                  {isVideoStreamMode ? (
                                    <Video className="h-3 w-3 shrink-0" aria-hidden="true" />
                                  ) : (
                                    <Play className="h-3 w-3 shrink-0" aria-hidden="true" />
                                  )}
                                  <span>{isVideoStreamMode ? 'Video' : 'Play'}</span>
                                </button>
                              )}
                            </div>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => onPlayRemoteTrack(track)}
                                className="flex-1 min-h-[36px] px-3 rounded-full bg-white/[0.08] hover:bg-white/18 text-xs font-medium text-slate-200 cursor-pointer flex items-center justify-center gap-1.5 whitespace-nowrap"
                              >
                                <Play className="h-3 w-3" aria-hidden="true" />
                                <span>Play</span>
                              </button>

                              {onOpenPlaylistPicker && (
                                <button
                                  type="button"
                                  onClick={() => onOpenPlaylistPicker(track)}
                                  aria-label={`Add ${track.title} to playlist`}
                                  className="min-h-[36px] min-w-[36px] rounded-full hover:bg-white/12 flex items-center justify-center cursor-pointer"
                                >
                                  <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                                </button>
                              )}

                              <button
                                type="button"
                                onClick={() => onToggleLike(track.id)}
                                aria-label={isLiked ? `Unlike ${track.title}` : `Like ${track.title}`}
                                aria-pressed={isLiked}
                                className="min-h-[36px] min-w-[36px] rounded-full hover:bg-white/12 flex items-center justify-center cursor-pointer"
                              >
                                <Heart
                                  className={`h-4 w-4 ${
                                    isLiked ? 'fill-rose-400 text-rose-400' : 'text-slate-400'
                                  }`}
                                  aria-hidden="true"
                                />
                              </button>
                            </>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      ) : (
        <section
          aria-label="Empty Home Feed"
          className="liquid-glass rounded-[32px] p-8 sm:p-10 text-center space-y-3"
        >
          <Music2 className="h-9 w-9 text-sky-300 mx-auto" aria-hidden="true" />
          <h2 className="font-display text-lg font-semibold text-white">
            Ready to Stream Live Music
          </h2>
          <p className="text-sm text-slate-400 max-w-md mx-auto">
            Search any song by name or paste a YouTube link above to start streaming immediately.
          </p>
          <div className="pt-2">
            <LiquidButton
              type="button"
              variant="subtle"
              onClick={onRefreshHome}
              className="h-10 px-5 rounded-full text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry Loading Categories</span>
            </LiquidButton>
          </div>
        </section>
      )}
    </div>
  );
}
