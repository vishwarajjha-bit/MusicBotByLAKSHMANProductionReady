import {
  Cloud,
  Heart,
  ListMusic,
  ListPlus,
  MessageSquare,
  Play,
  Plus,
  Radio,
  Share2,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { motion } from 'motion/react';
import { useState, type FormEvent } from 'react';
import type {
  GroupRecentsData,
  GroupUserRecentsData,
  Playlist,
  PlaylistShareKind,
  Track,
} from '../types/music';
import { formatDuration, validatePlaylistName } from '../utils/playerLogic';
import { requestTelegramWriteAccess } from '../utils/telegramBridge';
import { LiquidButton } from './LiquidSurface';

interface CrateViewProps {
  tracks: Track[];
  likedIds: string[];
  playlists: Playlist[];
  recentIds: string[];
  groupRecents: GroupRecentsData | null;
  groupUserRecents: GroupUserRecentsData | null;
  allGroupRecents: GroupRecentsData[];
  allGroupUserRecents: GroupUserRecentsData[];
  activeVcChatId: string | null;
  activeGroupTitle: string | null;
  currentTrack: Track;
  isVcMode: boolean;
  canQueuePlaylistToVc: boolean;
  isTelegramEnv: boolean;
  cloudSynced: boolean;
  onPlayTrack: (trackId: string) => void;
  onPlayTracks: (tracks: Track[]) => void;
  onPlayPlaylist: (playlist: Playlist) => void;
  onQueueTracksToVc: (tracks: Track[], label: string) => void;
  onSharePlaylist: (params: {
    kind: PlaylistShareKind;
    name: string;
    playlistId?: string;
    chatId?: string;
    tracks: Track[];
  }) => void;
  onCreatePlaylist: (name: string) => void;
  onAddCurrentToPlaylist: (playlistId: string) => void;
  onRemoveFromPlaylist: (playlistId: string, trackId: string) => void;
  onDeletePlaylist: (playlistId: string) => void;
  onOpenPlaylistPicker: (track: Track) => void;
  onToggleLike: (trackId: string) => void;
}

type CrateSection = 'saved' | 'playlists' | 'my_recents' | 'group_recents';

export function CrateView({
  tracks,
  likedIds,
  playlists,
  recentIds,
  groupRecents,
  groupUserRecents,
  allGroupRecents,
  allGroupUserRecents,
  activeVcChatId,
  activeGroupTitle,
  currentTrack,
  isVcMode,
  canQueuePlaylistToVc,
  isTelegramEnv,
  cloudSynced,
  onPlayTrack,
  onPlayTracks,
  onPlayPlaylist,
  onQueueTracksToVc,
  onSharePlaylist,
  onCreatePlaylist,
  onAddCurrentToPlaylist,
  onRemoveFromPlaylist,
  onDeletePlaylist,
  onOpenPlaylistPicker,
  onToggleLike,
}: CrateViewProps) {
  const [section, setSection] = useState<CrateSection>('saved');
  const [newPlaylistName, setNewPlaylistName] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [dmState, setDmState] = useState<'idle' | 'requesting' | 'granted' | 'denied' | 'web'>('idle');

  const isIdle = currentTrack.id === 'idle';
  const trackMap = new Map(tracks.map((t) => [t.id, t]));
  const likedTracks = likedIds.map((id) => trackMap.get(id)).filter((t): t is Track => Boolean(t));
  const recentTracks = recentIds
    .map((id) => trackMap.get(id))
    .filter((t): t is Track => Boolean(t))
    .slice(0, 10);
  const activeGroupRecentTracks = (groupRecents?.tracks || []).slice(0, 15);
  const activeGroupUserTracks = (groupUserRecents?.tracks || []).slice(0, 10);

  // Deduplicated list of all other groups' Group Recents (excluding the currently active VC group)
  const otherGroupRecents = allGroupRecents.filter(
    (g) => !activeVcChatId || g.chatId !== activeVcChatId
  );
  // Deduplicated list of per-group personal request lists (excluding the currently active VC group)
  const otherGroupUserRecents = allGroupUserRecents.filter(
    (g) => !activeVcChatId || g.chatId !== activeVcChatId
  );

  // Badge count for the Group Recents tab: active group's count when in a group, else latest known group's count
  const groupTabCount = activeVcChatId
    ? activeGroupRecentTracks.length
    : allGroupRecents[0]?.tracks.length ?? 0;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const validation = validatePlaylistName(
      newPlaylistName,
      playlists.map((p) => p.name)
    );
    if (!validation.valid) {
      setFormError(validation.error);
      return;
    }
    onCreatePlaylist(validation.name);
    setNewPlaylistName('');
    setFormError(null);
  };

  const handleRequestBotDm = async () => {
    setDmState('requesting');
    const result = await requestTelegramWriteAccess();
    if (!result.supported) {
      setDmState('web');
      return;
    }
    setDmState(result.granted ? 'granted' : 'denied');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl sm:text-3xl font-semibold text-white">
            Your Music Crate
          </h1>
          <p className="text-sm text-slate-400 mt-1 flex items-center gap-1.5">
            <Cloud className="h-3.5 w-3.5 text-sky-300 shrink-0" aria-hidden="true" />
            <span>
              {cloudSynced
                ? 'Cross-device cloud playlists, personal Recents (10), and Group Recents (15)'
                : 'Liked tracks, personal playlists, and recently played history'}
            </span>
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Crate sections"
          className="grid grid-cols-2 sm:inline-flex items-center gap-1 rounded-[24px] sm:rounded-full liquid-glass-subtle p-1.5 sm:p-1 w-full sm:w-auto self-start"
        >
          {(
            [
              { id: 'saved', label: `Saved (${likedTracks.length})` },
              { id: 'playlists', label: `Playlists (${playlists.length})` },
              { id: 'my_recents', label: `My Recents (${recentTracks.length}/10)` },
              { id: 'group_recents', label: `Group Recents (${groupTabCount}/15)` },
            ] as const
          ).map((tab) => {
            const active = section === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setSection(tab.id)}
                className={`relative liquid-press min-h-[40px] px-3 sm:px-4 rounded-2xl sm:rounded-full text-xs font-medium whitespace-nowrap text-center cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300/80 ${
                  active ? 'text-white' : 'text-slate-300 hover:text-white'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="crate-tab-pill"
                    aria-hidden="true"
                    transition={{
                      type: 'spring',
                      stiffness: 420,
                      damping: 22,
                      mass: 0.88,
                    }}
                    className="absolute inset-0 rounded-2xl sm:rounded-full liquid-glass-elevated"
                  />
                )}
                <span className="relative z-10">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Section: Saved Tracks */}
      {section === 'saved' && (
        <section aria-label="Saved Tracks" className="liquid-glass rounded-[32px] p-4 sm:p-6">
          {likedTracks.length === 0 ? (
            <div className="py-12 text-center space-y-2">
              <p className="text-base font-medium text-white">No saved tracks yet</p>
              <p className="text-sm text-slate-400">
                Tap the heart icon on any song in Home or Soundstage to save it here.
              </p>
            </div>
          ) : (
            <ul className="space-y-2">
              {likedTracks.map((track) => (
                <li key={track.id} className="glass-row rounded-2xl p-2 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => onPlayTrack(track.id)}
                    aria-label={`Play ${track.title} by ${track.artist}`}
                    className="flex flex-1 min-w-0 items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                  >
                    <img
                      src={track.coverUrl}
                      alt=""
                      referrerPolicy="no-referrer"
                      className="h-12 w-12 rounded-xl object-cover border border-white/15 shrink-0"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm sm:text-base font-medium text-white truncate">
                        {track.title}
                      </p>
                      <p className="text-xs text-slate-400 truncate">
                        {track.artist} ·{' '}
                        <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                      </p>
                    </div>
                  </button>

                  <div className="flex items-center gap-1 shrink-0">
                    <LiquidButton
                      type="button"
                      variant="ghost"
                      onClick={() => onOpenPlaylistPicker(track)}
                      aria-label={`Add ${track.title} to playlist`}
                      className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                    >
                      <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                    </LiquidButton>
                    <LiquidButton
                      type="button"
                      variant="ghost"
                      onClick={() => onToggleLike(track.id)}
                      aria-label={`Remove ${track.title} from saved`}
                      className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                    >
                      <Heart className="h-4 w-4 fill-rose-400 text-rose-400" aria-hidden="true" />
                    </LiquidButton>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Section: Playlists + Creation Form (Cloud Synced Cross-Device) */}
      {section === 'playlists' && (
        <div className="space-y-6">
          <form
            onSubmit={handleSubmit}
            className="liquid-glass rounded-[32px] p-5 sm:p-6 space-y-3"
            noValidate
          >
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="new-playlist-input" className="block text-sm font-medium text-white">
                Create Cross-Device Playlist
              </label>
              <span className="text-xs text-slate-400 font-mono-tabular">
                Synced across all devices
              </span>
            </div>
            <div className="flex flex-col sm:flex-row gap-3">
              <input
                id="new-playlist-input"
                type="text"
                value={newPlaylistName}
                onChange={(e) => {
                  setNewPlaylistName(e.target.value);
                  if (formError) setFormError(null);
                }}
                placeholder="e.g. Late Night Mix"
                aria-invalid={formError ? 'true' : 'false'}
                className="flex-1 h-11 px-5 rounded-full bg-black/40 border border-white/15 text-sm text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-300/80"
              />
              <LiquidButton
                type="submit"
                variant="primary"
                className="h-11 px-6 rounded-full text-sm whitespace-nowrap shrink-0"
              >
                <ListPlus className="h-4 w-4" aria-hidden="true" />
                <span>Create Playlist</span>
              </LiquidButton>
            </div>
            {formError && (
              <p role="alert" className="text-xs text-rose-300">
                {formError}
              </p>
            )}
          </form>

          {playlists.length === 0 ? (
            <div className="liquid-glass rounded-[32px] p-10 text-center space-y-2">
              <p className="text-base font-medium text-white">No custom playlists yet</p>
              <p className="text-sm text-slate-400">
                Create a playlist above — it syncs to your account so you can access &amp; share it from any device.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {playlists.map((playlist) => {
                const items = playlist.trackIds
                  .map((id) => trackMap.get(id))
                  .filter((t): t is Track => Boolean(t));
                const alreadyHasCurrent = !isIdle && playlist.trackIds.includes(currentTrack.id);

                return (
                  <article
                    key={playlist.id}
                    className="liquid-glass rounded-[32px] p-5 sm:p-6 flex flex-col justify-between gap-4"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <h2 className="font-display text-lg font-semibold text-white truncate">
                            {playlist.name}
                          </h2>
                          <p className="text-xs text-slate-400 mt-0.5 font-mono-tabular">
                            {items.length} {items.length === 1 ? 'track' : 'tracks'} · Created{' '}
                            {playlist.createdAt}
                          </p>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <LiquidButton
                            type="button"
                            variant="elevated"
                            onClick={() => onPlayPlaylist(playlist)}
                            disabled={items.length === 0}
                            aria-label={`Play playlist ${playlist.name}`}
                            className="min-h-[42px] min-w-[42px] rounded-full shrink-0"
                          >
                            <Play className="h-4 w-4 translate-x-[1px]" aria-hidden="true" />
                          </LiquidButton>
                          <LiquidButton
                            type="button"
                            variant="subtle"
                            onClick={() =>
                              onSharePlaylist({
                                kind: 'custom',
                                name: playlist.name,
                                playlistId: playlist.id,
                                tracks: items,
                              })
                            }
                            aria-label={`Share playlist ${playlist.name}`}
                            className="min-h-[42px] min-w-[42px] rounded-full shrink-0 text-sky-200"
                          >
                            <Share2 className="h-4 w-4" aria-hidden="true" />
                          </LiquidButton>
                          <LiquidButton
                            type="button"
                            variant="ghost"
                            onClick={() => onDeletePlaylist(playlist.id)}
                            aria-label={`Delete playlist ${playlist.name}`}
                            className="min-h-[42px] min-w-[42px] rounded-full shrink-0 text-slate-400 hover:text-rose-300"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                          </LiquidButton>
                        </div>
                      </div>
                      <p className="mt-2 text-xs text-slate-400">
                        {items.length > 0
                          ? 'Tap Share to get a /play link that queues this entire playlist in any group.'
                          : 'Use the + Playlist button on any song in Home, Search, or Stage to add tracks here.'}
                      </p>

                      {items.length > 0 && (
                        <ul className="mt-3.5 space-y-1.5 border-t border-white/10 pt-3 max-h-52 overflow-y-auto pr-0.5">
                          {items.map((t) => (
                            <li
                              key={t.id}
                              className="glass-row rounded-xl px-2.5 py-1.5 text-xs text-slate-200 flex items-center justify-between gap-2"
                            >
                              <button
                                type="button"
                                onClick={() => onPlayTrack(t.id)}
                                aria-label={`Play ${t.title} from ${playlist.name}`}
                                className="flex-1 min-w-0 text-left truncate hover:text-sky-200 cursor-pointer"
                              >
                                {t.title} — <span className="text-slate-400">{t.artist}</span>
                              </button>
                              <span className="font-mono-tabular text-slate-400 shrink-0">
                                {formatDuration(t.duration)}
                              </span>
                              <button
                                type="button"
                                onClick={() => onRemoveFromPlaylist(playlist.id, t.id)}
                                aria-label={`Remove ${t.title} from ${playlist.name}`}
                                className="h-7 w-7 rounded-full hover:bg-white/15 flex items-center justify-center text-slate-400 hover:text-rose-300 cursor-pointer shrink-0"
                              >
                                <X className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div className="pt-2 border-t border-white/10 flex flex-wrap items-center justify-between gap-2">
                      {canQueuePlaylistToVc && items.length > 0 ? (
                        <LiquidButton
                          type="button"
                          variant="primary"
                          onClick={() => onQueueTracksToVc(items, playlist.name)}
                          aria-label={`Queue playlist ${playlist.name} to Group VC`}
                          className="h-10 px-4 rounded-full text-xs whitespace-nowrap"
                        >
                          <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Queue to VC</span>
                        </LiquidButton>
                      ) : (
                        <span />
                      )}

                      <LiquidButton
                        type="button"
                        variant="subtle"
                        onClick={() => onAddCurrentToPlaylist(playlist.id)}
                        disabled={isIdle || alreadyHasCurrent}
                        className="h-10 px-4 rounded-full text-xs whitespace-nowrap"
                      >
                        <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>
                          {isIdle
                            ? 'Play a song first'
                            : alreadyHasCurrent
                              ? `"${currentTrack.title}" Added`
                              : `Add "${currentTrack.title}"`}
                        </span>
                      </LiquidButton>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Section: My Recents (Per-Group Personal Requests Max 10 + Global My Recents Max 10) */}
      {section === 'my_recents' && (
        <div className="space-y-6">
          {/* Active Group's Personal Requested Songs (Max 10 FIFO) */}
          {(activeVcChatId || isVcMode) && (
            <section
              aria-label="My Requests in This Group"
              className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="font-display text-lg font-semibold text-white">
                    My Requests · {groupUserRecents?.groupTitle || activeGroupTitle || 'This Group'} (
                    {activeGroupUserTracks.length}/10)
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Songs YOU personally requested in this group VC (max 10, oldest removes automatically).
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <LiquidButton
                    type="button"
                    variant="subtle"
                    disabled={activeGroupUserTracks.length === 0}
                    onClick={() => onPlayTracks(activeGroupUserTracks)}
                    aria-label="Play My Requests in this group"
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Play Personal</span>
                  </LiquidButton>
                  {canQueuePlaylistToVc && (
                    <LiquidButton
                      type="button"
                      variant="primary"
                      disabled={activeGroupUserTracks.length === 0}
                      onClick={() =>
                        onQueueTracksToVc(
                          activeGroupUserTracks,
                          `My Requests · ${groupUserRecents?.groupTitle || activeGroupTitle || 'Group'}`
                        )
                      }
                      aria-label="Queue My Group Requests to VC"
                      className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                    >
                      <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Queue to VC</span>
                    </LiquidButton>
                  )}
                  <LiquidButton
                    type="button"
                    variant="elevated"
                    disabled={activeGroupUserTracks.length === 0}
                    onClick={() =>
                      onSharePlaylist({
                        kind: 'group_user_recents',
                        name: `My Requests · ${groupUserRecents?.groupTitle || activeGroupTitle || 'Group'}`,
                        chatId: activeVcChatId || groupUserRecents?.chatId,
                        tracks: activeGroupUserTracks,
                      })
                    }
                    aria-label="Share My Requests in this group"
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap text-sky-200"
                  >
                    <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Share</span>
                  </LiquidButton>
                </div>
              </div>

              {activeGroupUserTracks.length === 0 ? (
                <div className="py-8 text-center space-y-1.5 border-t border-white/10">
                  <p className="text-sm font-medium text-white">No personal requests in this group yet</p>
                  <p className="text-xs text-slate-400">
                    Songs you request with /play in this group will automatically collect here (up to 10 songs).
                  </p>
                </div>
              ) : (
                <ul className="space-y-2 border-t border-white/10 pt-3">
                  {activeGroupUserTracks.map((track, idx) => (
                    <li
                      key={`${track.id}-${idx}`}
                      className="glass-row rounded-2xl p-2 flex items-center justify-between gap-2"
                    >
                      <button
                        type="button"
                        onClick={() => onPlayTrack(track.id)}
                        aria-label={`Play ${track.title} from My Group Requests`}
                        className="flex-1 min-w-0 flex items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                      >
                        <span className="w-5 text-center text-xs font-mono-tabular text-slate-400 shrink-0">
                          {idx + 1}
                        </span>
                        <img
                          src={track.coverUrl}
                          alt=""
                          referrerPolicy="no-referrer"
                          className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-white truncate">{track.title}</p>
                          <p className="text-xs text-slate-400 truncate">
                            {track.artist} ·{' '}
                            <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                          </p>
                        </div>
                      </button>
                      <LiquidButton
                        type="button"
                        variant="ghost"
                        onClick={() => onOpenPlaylistPicker(track)}
                        aria-label={`Add ${track.title} to playlist`}
                        className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                      >
                        <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                      </LiquidButton>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {/* Overall Cross-Device Personal Recents (Max 10 FIFO) */}
          <section aria-label="My Recents Playlist" className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="font-display text-lg font-semibold text-white">
                  All My Recents ({recentTracks.length}/10)
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Synced to your Telegram account across all devices. Auto-collects your requested &amp; manually played songs (max 10).
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <LiquidButton
                  type="button"
                  variant="subtle"
                  disabled={recentTracks.length === 0}
                  onClick={() => onPlayTracks(recentTracks)}
                  aria-label="Play My Recents playlist"
                  className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Play All</span>
                </LiquidButton>
                {canQueuePlaylistToVc && (
                  <LiquidButton
                    type="button"
                    variant="primary"
                    disabled={recentTracks.length === 0}
                    onClick={() => onQueueTracksToVc(recentTracks, 'My Recents')}
                    aria-label="Queue My Recents to Group VC"
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                  >
                    <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Queue to VC</span>
                  </LiquidButton>
                )}
                <LiquidButton
                  type="button"
                  variant="elevated"
                  disabled={recentTracks.length === 0}
                  onClick={() =>
                    onSharePlaylist({
                      kind: 'user_recents',
                      name: 'My Recents',
                      tracks: recentTracks,
                    })
                  }
                  aria-label="Share My Recents playlist"
                  className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap text-sky-200"
                >
                  <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Share</span>
                </LiquidButton>
              </div>
            </div>

            {recentTracks.length === 0 ? (
              <div className="py-10 text-center space-y-2 border-t border-white/10">
                <p className="text-base font-medium text-white">No recent requests yet</p>
                <p className="text-sm text-slate-400">
                  Songs you request via /play in any group or manually play here automatically build your 10-track cloud Recents.
                </p>
              </div>
            ) : (
              <ul className="space-y-2 border-t border-white/10 pt-3">
                {recentTracks.map((track, idx) => (
                  <li key={`${track.id}-${idx}`} className="glass-row rounded-2xl p-2 flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => onPlayTrack(track.id)}
                      aria-label={`Play ${track.title} by ${track.artist}`}
                      className="flex-1 min-w-0 flex items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                    >
                      <span className="w-5 text-center text-xs font-mono-tabular text-slate-400 shrink-0">
                        {idx + 1}
                      </span>
                      <img
                        src={track.coverUrl}
                        alt=""
                        referrerPolicy="no-referrer"
                        className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-white truncate">
                          {track.title}
                        </p>
                        <p className="text-xs text-slate-400 truncate">
                          {track.artist} ·{' '}
                          <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                        </p>
                      </div>
                    </button>
                    <LiquidButton
                      type="button"
                      variant="ghost"
                      onClick={() => onOpenPlaylistPicker(track)}
                      aria-label={`Add ${track.title} to playlist`}
                      className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                    >
                      <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                    </LiquidButton>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Other Groups Where You Requested Songs (Accessible from DM & Any Device) */}
          {otherGroupUserRecents.map((entry) => (
            <section
              key={`gur-${entry.chatId}`}
              aria-label={`My Requests in ${entry.groupTitle}`}
              className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="font-display text-base sm:text-lg font-semibold text-white">
                    My Requests · {entry.groupTitle} ({entry.tracks.length}/10)
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Your personal requests from this group — ready to play natively or share anywhere.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <LiquidButton
                    type="button"
                    variant="subtle"
                    disabled={entry.tracks.length === 0}
                    onClick={() => onPlayTracks(entry.tracks)}
                    aria-label={`Play My Requests from ${entry.groupTitle}`}
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Play Personal</span>
                  </LiquidButton>
                  <LiquidButton
                    type="button"
                    variant="elevated"
                    disabled={entry.tracks.length === 0}
                    onClick={() =>
                      onSharePlaylist({
                        kind: 'group_user_recents',
                        name: `My Requests · ${entry.groupTitle}`,
                        chatId: entry.chatId,
                        tracks: entry.tracks,
                      })
                    }
                    aria-label={`Share My Requests from ${entry.groupTitle}`}
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap text-sky-200"
                  >
                    <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Share</span>
                  </LiquidButton>
                </div>
              </div>
              <ul className="space-y-2 border-t border-white/10 pt-3">
                {entry.tracks.slice(0, 10).map((track, idx) => (
                  <li
                    key={`${entry.chatId}-${track.id}-${idx}`}
                    className="glass-row rounded-2xl p-2 flex items-center justify-between gap-2"
                  >
                    <button
                      type="button"
                      onClick={() => onPlayTrack(track.id)}
                      aria-label={`Play ${track.title} from ${entry.groupTitle}`}
                      className="flex-1 min-w-0 flex items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                    >
                      <span className="w-5 text-center text-xs font-mono-tabular text-slate-400 shrink-0">
                        {idx + 1}
                      </span>
                      <img
                        src={track.coverUrl}
                        alt=""
                        referrerPolicy="no-referrer"
                        className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-white truncate">{track.title}</p>
                        <p className="text-xs text-slate-400 truncate">
                          {track.artist} ·{' '}
                          <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                        </p>
                      </div>
                    </button>
                    <LiquidButton
                      type="button"
                      variant="ghost"
                      onClick={() => onOpenPlaylistPicker(track)}
                      aria-label={`Add ${track.title} to playlist`}
                      className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                    >
                      <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                    </LiquidButton>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      {/* Section: Dedicated Group Recents Tab (Always Visible — Active Group + All Participated Groups, Max 15 FIFO) */}
      {section === 'group_recents' && (
        <div className="space-y-6">
          {/* Active Group VC's Overall Recents (Max 15 FIFO) */}
          {(activeVcChatId || groupRecents) && (
            <section
              aria-label="Group Recents Playlist"
              className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="font-display text-lg font-semibold text-white flex items-center gap-2">
                    <Users className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
                    <span>
                      {groupRecents?.groupTitle || activeGroupTitle || 'This Group'} · Group Recents (
                      {activeGroupRecentTracks.length}/15)
                    </span>
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {canQueuePlaylistToVc
                      ? 'Auto-saved group VC history (max 15). Play natively in Personal Mode, Share, or Queue All to VC.'
                      : 'Auto-saved group VC history (max 15). Everyone can play natively in Personal Mode or Share; Group Admins can queue to VC.'}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <LiquidButton
                    type="button"
                    variant="subtle"
                    disabled={activeGroupRecentTracks.length === 0}
                    onClick={() => onPlayTracks(activeGroupRecentTracks)}
                    aria-label="Play Group Recents in Personal Mode"
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Play Personal</span>
                  </LiquidButton>
                  {canQueuePlaylistToVc && (
                    <LiquidButton
                      type="button"
                      variant="primary"
                      disabled={activeGroupRecentTracks.length === 0}
                      onClick={() =>
                        onQueueTracksToVc(
                          activeGroupRecentTracks,
                          groupRecents?.groupTitle
                            ? `${groupRecents.groupTitle} Group Recents`
                            : 'Group Recents'
                        )
                      }
                      aria-label="Queue Group Recents to Group VC"
                      className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                    >
                      <ListMusic className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Queue All to VC</span>
                    </LiquidButton>
                  )}
                  <LiquidButton
                    type="button"
                    variant="elevated"
                    disabled={activeGroupRecentTracks.length === 0}
                    onClick={() =>
                      onSharePlaylist({
                        kind: 'group_recents',
                        name: groupRecents?.groupTitle
                          ? `${groupRecents.groupTitle} · Group Recents`
                          : 'Group Recents',
                        chatId: activeVcChatId || groupRecents?.chatId,
                        tracks: activeGroupRecentTracks,
                      })
                    }
                    aria-label="Share Group Recents playlist"
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap text-sky-200"
                  >
                    <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Share</span>
                  </LiquidButton>
                </div>
              </div>

              {activeGroupRecentTracks.length === 0 ? (
                <div className="py-10 text-center space-y-1.5 border-t border-white/10">
                  <p className="text-sm font-medium text-white">No group VC songs recorded yet</p>
                  <p className="text-xs text-slate-400">
                    Every song playing or finished in this group VC automatically appears here (latest 15 tracks).
                  </p>
                </div>
              ) : (
                <ul className="space-y-2 border-t border-white/10 pt-3">
                  {activeGroupRecentTracks.map((track, idx) => (
                    <li
                      key={`${track.id}-${idx}`}
                      className="glass-row rounded-2xl p-2 flex items-center justify-between gap-2"
                    >
                      <button
                        type="button"
                        onClick={() => onPlayTrack(track.id)}
                        aria-label={`Play ${track.title} from Group Recents`}
                        className="flex-1 min-w-0 flex items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                      >
                        <span className="w-5 text-center text-xs font-mono-tabular text-slate-400 shrink-0">
                          {idx + 1}
                        </span>
                        <img
                          src={track.coverUrl}
                          alt=""
                          referrerPolicy="no-referrer"
                          className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-white truncate">{track.title}</p>
                          <p className="text-xs text-slate-400 truncate">
                            {track.artist} ·{' '}
                            <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                          </p>
                        </div>
                      </button>
                      <LiquidButton
                        type="button"
                        variant="ghost"
                        onClick={() => onOpenPlaylistPicker(track)}
                        aria-label={`Save ${track.title} to personal playlist`}
                        className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                      >
                        <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                      </LiquidButton>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {/* Other Groups' Auto-Generated Group Recents (Always Accessible Even From DM) */}
          {otherGroupRecents.map((entry) => (
            <section
              key={`gr-${entry.chatId}`}
              aria-label={`${entry.groupTitle} Group Recents`}
              className="liquid-glass rounded-[32px] p-4 sm:p-6 space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="font-display text-lg font-semibold text-white flex items-center gap-2">
                    <Users className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
                    <span>
                      {entry.groupTitle} · Group Recents ({entry.tracks.length}/15)
                    </span>
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Auto-saved songs from this group VC. Play natively in Personal Mode or Share a /play link.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <LiquidButton
                    type="button"
                    variant="subtle"
                    disabled={entry.tracks.length === 0}
                    onClick={() => onPlayTracks(entry.tracks)}
                    aria-label={`Play ${entry.groupTitle} Group Recents in Personal Mode`}
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Play Personal</span>
                  </LiquidButton>
                  <LiquidButton
                    type="button"
                    variant="elevated"
                    disabled={entry.tracks.length === 0}
                    onClick={() =>
                      onSharePlaylist({
                        kind: 'group_recents',
                        name: `${entry.groupTitle} · Group Recents`,
                        chatId: entry.chatId,
                        tracks: entry.tracks,
                      })
                    }
                    aria-label={`Share ${entry.groupTitle} Group Recents`}
                    className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap text-sky-200"
                  >
                    <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Share</span>
                  </LiquidButton>
                </div>
              </div>

              {entry.tracks.length === 0 ? (
                <div className="py-6 text-center border-t border-white/10">
                  <p className="text-xs text-slate-400">No songs recorded in this group yet.</p>
                </div>
              ) : (
                <ul className="space-y-2 border-t border-white/10 pt-3">
                  {entry.tracks.slice(0, 15).map((track, idx) => (
                    <li
                      key={`${entry.chatId}-${track.id}-${idx}`}
                      className="glass-row rounded-2xl p-2 flex items-center justify-between gap-2"
                    >
                      <button
                        type="button"
                        onClick={() => onPlayTrack(track.id)}
                        aria-label={`Play ${track.title} from ${entry.groupTitle}`}
                        className="flex-1 min-w-0 flex items-center gap-3.5 text-left p-1 rounded-xl cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                      >
                        <span className="w-5 text-center text-xs font-mono-tabular text-slate-400 shrink-0">
                          {idx + 1}
                        </span>
                        <img
                          src={track.coverUrl}
                          alt=""
                          referrerPolicy="no-referrer"
                          className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-white truncate">{track.title}</p>
                          <p className="text-xs text-slate-400 truncate">
                            {track.artist} ·{' '}
                            <span className="font-mono-tabular">{formatDuration(track.duration)}</span>
                          </p>
                        </div>
                      </button>
                      <LiquidButton
                        type="button"
                        variant="ghost"
                        onClick={() => onOpenPlaylistPicker(track)}
                        aria-label={`Save ${track.title} to personal playlist`}
                        className="min-h-[44px] min-w-[44px] rounded-full shrink-0"
                      >
                        <ListPlus className="h-4 w-4 text-sky-200" aria-hidden="true" />
                      </LiquidButton>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}

          {/* Empty state when opened from DM with zero group history yet */}
          {!activeVcChatId && !groupRecents && otherGroupRecents.length === 0 && (
            <section
              aria-label="Group Recents Empty State"
              className="liquid-glass rounded-[32px] p-8 sm:p-10 text-center space-y-2.5"
            >
              <div className="mx-auto h-11 w-11 rounded-full liquid-glass-subtle flex items-center justify-center">
                <Users className="h-5 w-5 text-sky-300" aria-hidden="true" />
              </div>
              <h2 className="font-display text-lg font-semibold text-white">
                No Group Recents yet
              </h2>
              <p className="text-sm text-slate-400 max-w-md mx-auto">
                Open Ondine from any Telegram group&apos;s VC card or request songs in a group — every group&apos;s latest 15 tracks will automatically appear here.
              </p>
            </section>
          )}
        </div>
      )}

      {/* Official Telegram Bot DM Permission Opt-In (Anti-Spam Consent for DM Lyrics) */}
      <section
        aria-label="Bot Direct Message Permission"
        className="liquid-glass rounded-[28px] p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      >
        <div className="min-w-0 space-y-1">
          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
            <span>Direct Message Lyrics Permission</span>
          </h2>
          <p className="text-xs text-slate-400">
            Allow Ondine Bot via Telegram&apos;s official consent prompt so tapping{' '}
            <span className="text-slate-200">📝 Lyrics</span> on any group Now Playing card delivers lyrics straight to your DM without cluttering group chat.
          </p>
          {dmState === 'granted' && (
            <p role="status" className="text-xs text-emerald-300">
              Bot DM permission enabled. Group Now Playing lyrics will now arrive directly in your DM.
            </p>
          )}
          {dmState === 'denied' && (
            <p role="status" className="text-xs text-amber-200">
              Permission was dismissed. You can allow it anytime here or by tapping Start in the bot DM.
            </p>
          )}
          {dmState === 'web' && (
            <p role="status" className="text-xs text-sky-200">
              {isTelegramEnv &&
              Boolean(
                (window as unknown as { Telegram?: { WebApp?: { initData?: string } } }).Telegram
                  ?.WebApp?.initData
              )
                ? 'Update Telegram to grant write access, or open the bot DM and tap Start.'
                : 'Open Ondine inside Telegram to trigger Telegram’s official Bot DM consent popup.'}
            </p>
          )}
        </div>

        <LiquidButton
          type="button"
          variant={dmState === 'granted' ? 'subtle' : 'elevated'}
          disabled={dmState === 'requesting'}
          onClick={() => void handleRequestBotDm()}
          className="h-10 px-5 rounded-full text-xs font-medium whitespace-nowrap shrink-0 self-start sm:self-center"
        >
          <MessageSquare className="h-4 w-4 text-sky-300" aria-hidden="true" />
          <span>
            {dmState === 'requesting'
              ? 'Waiting for Telegram…'
              : dmState === 'granted'
                ? 'Bot DM Allowed'
                : 'Allow Bot DM'}
          </span>
        </LiquidButton>
      </section>
    </div>
  );
}
