import { Info } from 'lucide-react';
import { MotionConfig } from 'motion/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AboutDeveloperView } from './components/AboutDeveloperView';
import { AmbientBackdrop } from './components/AmbientBackdrop';
import { CrateView } from './components/CrateView';
import { CurrentsView } from './components/CurrentsView';
import { EqualizerView } from './components/EqualizerView';
import { FloatingMiniPlayer } from './components/FloatingMiniPlayer';
import { MobileDock } from './components/MobileDock';
import { PlaylistPickerModal } from './components/PlaylistPickerModal';
import {
  IncomingSharedPlaylistModal,
  SharePlaylistModal,
} from './components/SharePlaylistModal';
import { SoundstageView } from './components/SoundstageView';
import { TopBar } from './components/TopBar';
import { WaterWaveCanvas } from './components/WaterWaveCanvas';
import { WaveSurfaceView } from './components/WaveSurfaceView';
import { IDLE_TRACK, INITIAL_PLAYLISTS } from './data/catalog';
import { useAudioEngine } from './hooks/useAudioEngine';
import type {
  AppTab,
  CloudPlaylistTrack,
  EqPresetName,
  EqSettings,
  GroupRecentsData,
  GroupUserRecentsData,
  GroupVcAccess,
  GroupVcSession,
  HomeSection,
  IncomingSharedPlaylist,
  Playlist,
  PlaylistShareKind,
  RepeatMode,
  SharedPlaylistModalState,
  SpatialProfile,
  Track,
  VcActionType,
  VcStreamType,
} from './types/music';
import {
  addTrackToPlaylist,
  createPlaylistItem,
  deletePlaylistById,
  getScopedCrateStorageKey,
  loadCrateState,
  removeTrackFromPlaylist,
  saveCrateState,
} from './utils/crateStorage';
import { triggerHaptic } from './utils/haptics';
import {
  registerMediaSessionHandlers,
  syncMediaSessionMetadata,
  syncMediaSessionPlaybackState,
  syncMediaSessionPosition,
} from './utils/mediaSession';
import {
  clampEqGain,
  getEqPresetBands,
  getNextTrackIndex,
  getPrevTrackIndex,
  mapRemoteItemToTrack,
  normalizeTrackTitleKey,
  selectNextAutoplayTrack,
  shouldAutoRecoverStreamError,
  toggleItemInList,
} from './utils/playerLogic';
import { reorderQueueItems } from './utils/queueReorder';
import {
  getOrCreateGuestOwnerId,
  getTelegramInitData,
  initTelegramMiniApp,
  isVcSearchStartParam,
  parseSharedPlaylistFromStartParam,
  parseVcChatIdFromStartParam,
} from './utils/telegramBridge';

interface RemoteSearchPayload {
  id: string;
  vidid: string;
  title: string;
  artist: string;
  duration: number;
  coverUrl: string;
  sourceMirror: string;
  streamUrl: string;
}

export default function App() {
  const [telegramContext] = useState(() => initTelegramMiniApp());
  const initialVcChatId = useMemo(
    () => parseVcChatIdFromStartParam(telegramContext.startParam),
    [telegramContext.startParam]
  );
  const initialVcOpensSearch = useMemo(
    () => isVcSearchStartParam(telegramContext.startParam),
    [telegramContext.startParam]
  );

  // DM / Personal users and vcsearch_ links land on Home/Search; Group VC Control launches into Stage
  const [activeTab, setActiveTab] = useState<AppTab>(() =>
    initialVcChatId && !initialVcOpensSearch ? 'stage' : 'currents'
  );

  // Hydrate persisted personal Crate from account-scoped localStorage (prevents cross-account / legacy ghost tracks)
  const crateStorageKey = useMemo(
    () => getScopedCrateStorageKey(telegramContext.userId),
    [telegramContext.userId]
  );
  const [initialCrate] = useState(() =>
    loadCrateState(undefined, INITIAL_PLAYLISTS, getScopedCrateStorageKey(telegramContext.userId))
  );

  // Dynamic real track catalog & personal queue (zero fake demo templates)
  const [homeSections, setHomeSections] = useState<HomeSection[]>([]);
  const [homeLoading, setHomeLoading] = useState<boolean>(true);
  const [tracks, setTracks] = useState<Track[]>(() => initialCrate.savedTracks);
  const [queueIds, setQueueIds] = useState<string[]>([]);
  const [currentTrackId, setCurrentTrackId] = useState<string>('idle');
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [progress, setProgress] = useState<number>(0);
  const [shuffle, setShuffle] = useState<boolean>(false);
  const [repeatMode, setRepeatMode] = useState<RepeatMode>('off');
  const [autoplayEnabled, setAutoplayEnabled] = useState<boolean>(true);
  const [spatialProfile, setSpatialProfile] = useState<SpatialProfile>('Glass Hall');

  // Online multi-source search state
  const [remoteTracks, setRemoteTracks] = useState<Track[]>([]);
  const [remoteSource, setRemoteSource] = useState<string | null>(null);
  const [remoteSearching, setRemoteSearching] = useState<boolean>(false);
  const [remoteError, setRemoteError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Equalizer Studio state
  const [eq, setEq] = useState<EqSettings>({
    preset: 'Flat',
    bands: getEqPresetBands('Flat'),
    preamp: 0,
    bassBoost: 20,
    stereoWidth: 65,
  });

  // Personal Crate state (cloud-synced across devices + localStorage fallback)
  const [guestOwnerId] = useState(() => getOrCreateGuestOwnerId());
  const [cloudSynced, setCloudSynced] = useState<boolean>(false);
  const [likedIds, setLikedIds] = useState<string[]>(() => initialCrate.likedIds);
  const [playlists, setPlaylists] = useState<Playlist[]>(() => initialCrate.playlists);
  const [recentIds, setRecentIds] = useState<string[]>(() => initialCrate.recentIds.slice(0, 10));
  const [groupRecents, setGroupRecents] = useState<GroupRecentsData | null>(null);
  const [groupUserRecents, setGroupUserRecents] = useState<GroupUserRecentsData | null>(null);
  const [allGroupRecents, setAllGroupRecents] = useState<GroupRecentsData[]>([]);
  const [allGroupUserRecents, setAllGroupUserRecents] = useState<GroupUserRecentsData[]>([]);
  const [playlistPickerTrack, setPlaylistPickerTrack] = useState<Track | null>(null);
  const [shareModalState, setShareModalState] = useState<SharedPlaylistModalState | null>(null);
  const [incomingShared, setIncomingShared] = useState<IncomingSharedPlaylist | null>(null);
  const initialSharedPlaylistId = useMemo(
    () => parseSharedPlaylistFromStartParam(telegramContext.startParam),
    [telegramContext.startParam]
  );

  // Anti-repeat history & instant pre-download cache refs for Personal DM Autoplay
  const playedHistoryRef = useRef<{ vidids: string[]; titleKeys: string[] }>({
    vidids: [],
    titleKeys: [],
  });
  const autoplayBusyRef = useRef<boolean>(false);
  const preloadedAutoplayRef = useRef<{ forTrackId: string; nextTrack: Track } | null>(null);
  const preloadedQueuedRef = useRef<{ forTrackId: string; nextTrack: Track } | null>(null);
  const autoplayPrefetchPromiseRef = useRef<{
    forTrackId: string;
    promise: Promise<Track | null>;
  } | null>(null);
  const prefetchedKeysRef = useRef<Set<string>>(new Set());
  const consecutiveStreamFailsRef = useRef<number>(0);
  const autoSkipTimerRef = useRef<number | null>(null);
  const [autoSkipNotice, setAutoSkipNotice] = useState<string | null>(null);

  // Group VC Remote Control state (synced invisibly via backend bot bridge)
  const [vcSession, setVcSession] = useState<GroupVcSession | null>(null);
  const [vcAccess, setVcAccess] = useState<GroupVcAccess | null>(null);
  const [isVcMode, setIsVcMode] = useState<boolean>(() => Boolean(initialVcChatId));
  const [vcConnecting, setVcConnecting] = useState<boolean>(() => Boolean(initialVcChatId));
  const [vcDispatchingTrackId, setVcDispatchingTrackId] = useState<string | null>(null);
  const [vcStreamType, setVcStreamType] = useState<VcStreamType>('audio');
  const [vcControlError, setVcControlError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const userInteractedTabRef = useRef<boolean>(false);

  const trackMap = useMemo(() => new Map(tracks.map((t) => [t.id, t])), [tracks]);

  const currentTrack = useMemo(
    () => trackMap.get(currentTrackId) ?? IDLE_TRACK,
    [trackMap, currentTrackId]
  );

  const queue = useMemo(
    () => queueIds.map((id) => trackMap.get(id)).filter((t): t is Track => Boolean(t)),
    [queueIds, trackMap]
  );

  const mergeTracks = useCallback((incoming: Track[]) => {
    if (incoming.length === 0) return;
    setTracks((prev) => {
      const existing = new Set(prev.map((t) => t.id));
      const added = incoming.filter((t) => !existing.has(t.id));
      return added.length > 0 ? [...prev, ...added] : prev;
    });
  }, []);

  const recordPlayedHistory = useCallback((track: Track) => {
    if (!track || track.id === 'idle') return;
    const vid = (track.vidid || track.id).trim();
    const titleKey = normalizeTrackTitleKey(track.title);
    const hist = playedHistoryRef.current;
    if (vid && !hist.vidids.includes(vid)) {
      hist.vidids = [...hist.vidids.slice(-199), vid];
    }
    if (titleKey && !hist.titleKeys.includes(titleKey)) {
      hist.titleKeys = [...hist.titleKeys.slice(-199), titleKey];
    }
  }, []);

  const prefetchTrackToCache = useCallback(async (targetTrack: Track) => {
    if (!targetTrack || targetTrack.id === 'idle' || !targetTrack.streamUrl) return;
    const vid = (targetTrack.vidid || targetTrack.id).trim();
    if (!vid || prefetchedKeysRef.current.has(vid)) return;
    prefetchedKeysRef.current.add(vid);
    if (prefetchedKeysRef.current.size > 150) {
      const oldest = prefetchedKeysRef.current.values().next().value;
      if (oldest) prefetchedKeysRef.current.delete(oldest);
    }

    try {
      await fetch('/api/music/prefetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vidid: vid,
          title: targetTrack.title,
          dlType: 'audio',
        }),
      });
      // Warm the first 128 KB chunk into browser HTTP cache for instantaneous audio start
      await fetch(targetTrack.streamUrl, {
        headers: { Range: 'bytes=0-131071' },
      }).catch(() => {});
    } catch {
      prefetchedKeysRef.current.delete(vid);
    }
  }, []);

  const mapCloudTrackToAppTrack = useCallback((raw: CloudPlaylistTrack, idx: number): Track => {
    const cleanVid = (raw.vidid || raw.id || '').replace(/^yt-/, '').trim();
    const id = raw.id || (cleanVid ? `yt-${cleanVid}` : `cloud-${idx}`);
    const streamUrl = cleanVid
      ? `/api/music/stream?vidid=${encodeURIComponent(cleanVid)}&title=${encodeURIComponent(raw.title)}`
      : '';
    return mapRemoteItemToTrack(
      {
        id,
        vidid: cleanVid || id,
        title: raw.title,
        artist: raw.artist || 'Requested Track',
        duration: raw.duration || 0,
        coverUrl: raw.coverUrl || '',
        sourceMirror: 'Ondine Cloud',
        streamUrl,
      },
      idx
    );
  }, []);

  const toCloudTrackPayload = useCallback(
    (track: Track) => ({
      id: track.id,
      vidid: track.vidid || track.id.replace(/^yt-/, ''),
      title: track.title,
      artist: track.artist,
      duration: track.duration,
      coverUrl: track.coverUrl,
      streamType: 'audio' as const,
    }),
    []
  );

  const getPlaylistAuthBody = useCallback(
    () => ({
      initData: getTelegramInitData() || telegramContext.rawInitData,
      guestId: guestOwnerId,
    }),
    [telegramContext.rawInitData, guestOwnerId]
  );

  const selectAndPlayTrack = useCallback(
    (
      trackId: string,
      overrideTrack?: Track,
      options?: { appendToEnd?: boolean; recordToRecents?: boolean }
    ) => {
      const shouldRecordRecent = options?.recordToRecents !== false;
      const target = overrideTrack || trackMap.get(trackId);
      if (target) {
        recordPlayedHistory(target);
        if (shouldRecordRecent && (cloudSynced || telegramContext.rawInitData)) {
          void fetch('/api/playlists/recent', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              ...getPlaylistAuthBody(),
              track: toCloudTrackPayload(target),
            }),
          }).catch(() => {});
        }
      }
      setCurrentTrackId(trackId);
      setProgress(0);
      setIsPlaying(true);
      setQueueIds((prev) => {
        if (options?.appendToEnd) {
          return [...prev.filter((id) => id !== trackId), trackId];
        }
        return prev.includes(trackId) ? prev : [...prev, trackId];
      });
      if (shouldRecordRecent) {
        setRecentIds((prev) => [trackId, ...prev.filter((id) => id !== trackId)].slice(0, 10));
      }
    },
    [trackMap, recordPlayedHistory, getPlaylistAuthBody, toCloudTrackPayload, cloudSynced, telegramContext.rawInitData]
  );

  const resolveNextAutoplayCandidate = useCallback(
    async (baseTrack: Track): Promise<Track | null> => {
      recordPlayedHistory(baseTrack);
      const excludeVidids = playedHistoryRef.current.vidids.join(',');
      const excludeTitles = playedHistoryRef.current.titleKeys.join('||');
      const params = new URLSearchParams({
        vidid: baseTrack.vidid || '',
        title: baseTrack.title,
        excludeVidids,
        excludeTitles,
      });

      let picked: Track | null = null;
      try {
        const res = await fetch(`/api/music/related?${params.toString()}`);
        if (res.ok) {
          const data = (await res.json()) as { tracks?: RemoteSearchPayload[] };
          const candidates = (data.tracks || []).map((item, idx) =>
            mapRemoteItemToTrack(item, idx)
          );
          picked = selectNextAutoplayTrack(
            candidates,
            playedHistoryRef.current.vidids,
            playedHistoryRef.current.titleKeys
          );
        }
      } catch {
        // Fall through to unplayed loaded catalog pool
      }

      if (!picked && tracks.length > 0) {
        const shuffledCatalog = [...tracks].sort(() => Math.random() - 0.5);
        picked = selectNextAutoplayTrack(
          shuffledCatalog,
          playedHistoryRef.current.vidids,
          playedHistoryRef.current.titleKeys
        );
      }

      return picked;
    },
    [recordPlayedHistory, tracks]
  );

  // Immediately pre-download the next song (from Queue or Autoplay) the moment a track starts
  useEffect(() => {
    if (isVcMode || currentTrack.id === 'idle' || repeatMode === 'one') return;

    const activeQueue = queue.length > 0 ? queue : tracks;
    const currentIndex = activeQueue.findIndex((t) => t.id === currentTrack.id);
    const hasNextInQueue =
      activeQueue.length > 0 &&
      (shuffle ? activeQueue.length > 1 : currentIndex + 1 < activeQueue.length);

    if (hasNextInQueue) {
      if (
        shuffle &&
        preloadedQueuedRef.current?.forTrackId === currentTrack.id &&
        activeQueue.some((t) => t.id === preloadedQueuedRef.current?.nextTrack.id)
      ) {
        void prefetchTrackToCache(preloadedQueuedRef.current.nextTrack);
        return;
      }
      const nextIndex = getNextTrackIndex(currentIndex, activeQueue.length, repeatMode, shuffle);
      const nextQueued = nextIndex >= 0 ? activeQueue[nextIndex] : undefined;
      if (nextQueued && nextQueued.id !== currentTrack.id) {
        preloadedQueuedRef.current = { forTrackId: currentTrack.id, nextTrack: nextQueued };
        void prefetchTrackToCache(nextQueued);
      }
      return;
    }

    if (repeatMode === 'all' && activeQueue.length > 0) {
      const nextIndex = getNextTrackIndex(currentIndex, activeQueue.length, 'all', shuffle);
      const nextRepeat = nextIndex >= 0 ? activeQueue[nextIndex] : undefined;
      if (nextRepeat && nextRepeat.id !== currentTrack.id) {
        preloadedQueuedRef.current = { forTrackId: currentTrack.id, nextTrack: nextRepeat };
        void prefetchTrackToCache(nextRepeat);
      }
      return;
    }

    preloadedQueuedRef.current = null;
    if (!autoplayEnabled) {
      if (preloadedAutoplayRef.current?.forTrackId === currentTrack.id) {
        preloadedAutoplayRef.current = null;
      }
      return;
    }

    if (preloadedAutoplayRef.current?.forTrackId === currentTrack.id) {
      void prefetchTrackToCache(preloadedAutoplayRef.current.nextTrack);
      return;
    }
    if (autoplayPrefetchPromiseRef.current?.forTrackId === currentTrack.id) {
      return;
    }

    let cancelled = false;
    const trackIdSnapshot = currentTrack.id;
    const promise = resolveNextAutoplayCandidate(currentTrack)
      .then((picked) => {
        if (!cancelled && picked) {
          preloadedAutoplayRef.current = { forTrackId: trackIdSnapshot, nextTrack: picked };
          void prefetchTrackToCache(picked);
        }
        return picked;
      })
      .finally(() => {
        if (autoplayPrefetchPromiseRef.current?.forTrackId === trackIdSnapshot) {
          autoplayPrefetchPromiseRef.current = null;
        }
      });

    autoplayPrefetchPromiseRef.current = { forTrackId: trackIdSnapshot, promise };
    return () => {
      cancelled = true;
    };
  }, [
    currentTrack,
    isVcMode,
    repeatMode,
    queue,
    tracks,
    shuffle,
    autoplayEnabled,
    prefetchTrackToCache,
    resolveNextAutoplayCandidate,
  ]);

  const triggerPersonalAutoplay = useCallback(
    async (finishedTrack: Track): Promise<boolean> => {
      if (autoplayBusyRef.current) return false;
      autoplayBusyRef.current = true;
      recordPlayedHistory(finishedTrack);
      try {
        let picked: Track | null = null;
        if (preloadedAutoplayRef.current?.forTrackId === finishedTrack.id) {
          picked = preloadedAutoplayRef.current.nextTrack;
          preloadedAutoplayRef.current = null;
        } else if (autoplayPrefetchPromiseRef.current?.forTrackId === finishedTrack.id) {
          picked = await autoplayPrefetchPromiseRef.current.promise;
          if (preloadedAutoplayRef.current?.forTrackId === finishedTrack.id) {
            preloadedAutoplayRef.current = null;
          }
        } else {
          picked = await resolveNextAutoplayCandidate(finishedTrack);
        }

        if (!picked) return false;
        mergeTracks([picked]);
        selectAndPlayTrack(picked.id, picked, { appendToEnd: true, recordToRecents: false });
        return true;
      } catch {
        return false;
      } finally {
        autoplayBusyRef.current = false;
      }
    },
    [mergeTracks, selectAndPlayTrack, recordPlayedHistory, resolveNextAutoplayCandidate]
  );

  // Ref holder so handleTrackAdvance can trigger repeat-1 audio rewind cleanly
  const seekAudioRef = useRef<(seconds: number) => void>(() => {});

  const handleTrackAdvance = useCallback(() => {
    if (currentTrack.id === 'idle') return;

    if (repeatMode === 'one') {
      setProgress(0);
      seekAudioRef.current(0);
      setIsPlaying(true);
      return;
    }

    recordPlayedHistory(currentTrack);

    const activeQueue = queue.length > 0 ? queue : tracks;
    const currentIndex = activeQueue.findIndex((t) => t.id === currentTrack.id);
    const hasNextInQueue =
      activeQueue.length > 0 &&
      (shuffle ? activeQueue.length > 1 : currentIndex + 1 < activeQueue.length);

    if (hasNextInQueue) {
      const preQueued = preloadedQueuedRef.current;
      if (
        shuffle &&
        preQueued?.forTrackId === currentTrack.id &&
        activeQueue.some((t) => t.id === preQueued.nextTrack.id)
      ) {
        preloadedQueuedRef.current = null;
        selectAndPlayTrack(preQueued.nextTrack.id, preQueued.nextTrack);
        return;
      }
      const nextIndex = getNextTrackIndex(
        currentIndex,
        activeQueue.length,
        repeatMode,
        shuffle
      );
      if (nextIndex >= 0 && activeQueue[nextIndex]) {
        const nextTrack = activeQueue[nextIndex];
        preloadedQueuedRef.current = null;
        selectAndPlayTrack(nextTrack.id, nextTrack);
        return;
      }
    }

    if (repeatMode === 'all' && activeQueue.length > 0) {
      const preQueued = preloadedQueuedRef.current;
      if (
        shuffle &&
        preQueued?.forTrackId === currentTrack.id &&
        activeQueue.some((t) => t.id === preQueued.nextTrack.id)
      ) {
        preloadedQueuedRef.current = null;
        selectAndPlayTrack(preQueued.nextTrack.id, preQueued.nextTrack);
        return;
      }
      const nextIndex = getNextTrackIndex(currentIndex, activeQueue.length, 'all', shuffle);
      if (nextIndex >= 0 && activeQueue[nextIndex]) {
        const nextTrack = activeQueue[nextIndex];
        preloadedQueuedRef.current = null;
        if (nextTrack.id === currentTrack.id) {
          setProgress(0);
          seekAudioRef.current(0);
          setIsPlaying(true);
        } else {
          selectAndPlayTrack(nextTrack.id, nextTrack);
        }
        return;
      }
    }

    if (autoplayEnabled) {
      // Instant zero-await handoff when next Autoplay track is already resolved & cached
      if (preloadedAutoplayRef.current?.forTrackId === currentTrack.id) {
        const instantNext = preloadedAutoplayRef.current.nextTrack;
        preloadedAutoplayRef.current = null;
        mergeTracks([instantNext]);
        selectAndPlayTrack(instantNext.id, instantNext, { appendToEnd: true });
        return;
      }
      void triggerPersonalAutoplay(currentTrack).then((started) => {
        if (!started) {
          setIsPlaying(false);
          setProgress(0);
        }
      });
      return;
    }

    setIsPlaying(false);
    setProgress(0);
  }, [
    currentTrack,
    repeatMode,
    queue,
    tracks,
    shuffle,
    autoplayEnabled,
    mergeTracks,
    recordPlayedHistory,
    selectAndPlayTrack,
    triggerPersonalAutoplay,
  ]);

  const showTransientSkipNotice = useCallback((msg: string) => {
    setAutoSkipNotice(msg);
    if (autoSkipTimerRef.current !== null) {
      window.clearTimeout(autoSkipTimerRef.current);
    }
    autoSkipTimerRef.current = window.setTimeout(() => {
      setAutoSkipNotice(null);
      autoSkipTimerRef.current = null;
    }, 4500);
  }, []);

  useEffect(() => {
    return () => {
      if (autoSkipTimerRef.current !== null) {
        window.clearTimeout(autoSkipTimerRef.current);
      }
    };
  }, []);

  const handlePlayStarted = useCallback(() => {
    consecutiveStreamFailsRef.current = 0;
    setAutoSkipNotice(null);
  }, []);

  const handleStreamFailed = useCallback(
    (failedTrack: Track) => {
      if (isVcMode || failedTrack.id === 'idle') return;
      recordPlayedHistory(failedTrack);

      if (preloadedAutoplayRef.current?.nextTrack.id === failedTrack.id) {
        preloadedAutoplayRef.current = null;
      }

      const activeQueue = queue.length > 0 ? queue : tracks;
      const currentIndex = activeQueue.findIndex((t) => t.id === failedTrack.id);
      const otherQueued = activeQueue.filter((t) => t.id !== failedTrack.id);
      const hasNextCandidateInQueue =
        otherQueued.length > 0 &&
        (shuffle || repeatMode === 'all' || (currentIndex >= 0 && currentIndex + 1 < activeQueue.length));

      const canRecover = shouldAutoRecoverStreamError({
        isVcMode,
        autoplayEnabled,
        hasOtherQueuedTrack: hasNextCandidateInQueue,
        consecutiveFailures: consecutiveStreamFailsRef.current,
      });

      if (!canRecover) {
        consecutiveStreamFailsRef.current = 0;
        setIsPlaying(false);
        triggerHaptic('error');
        showTransientSkipNotice('Unable to stream right now. Tap another track to resume.');
        return;
      }

      consecutiveStreamFailsRef.current += 1;
      triggerHaptic('warning');
      showTransientSkipNotice('Track unavailable — skipping to next song…');

      // 1. Try next queued song (bypassing repeatMode==='one' so broken tracks never loop forever)
      if (hasNextCandidateInQueue) {
        const effectiveRepeat: RepeatMode = repeatMode === 'one' ? 'off' : repeatMode;
        const nextIdx = getNextTrackIndex(currentIndex, activeQueue.length, effectiveRepeat, shuffle);
        const nextTrack = nextIdx >= 0 ? activeQueue[nextIdx] : undefined;
        if (nextTrack && nextTrack.id !== failedTrack.id) {
          preloadedQueuedRef.current = null;
          selectAndPlayTrack(nextTrack.id, nextTrack, { recordToRecents: false });
          return;
        }
      }

      // 2. Otherwise seamlessly trigger Personal Autoplay so streaming never stops dead
      if (autoplayEnabled) {
        if (
          preloadedAutoplayRef.current?.forTrackId === failedTrack.id &&
          preloadedAutoplayRef.current.nextTrack.id !== failedTrack.id
        ) {
          const instantNext = preloadedAutoplayRef.current.nextTrack;
          preloadedAutoplayRef.current = null;
          mergeTracks([instantNext]);
          selectAndPlayTrack(instantNext.id, instantNext, {
            appendToEnd: true,
            recordToRecents: false,
          });
          return;
        }
        void triggerPersonalAutoplay(failedTrack).then((started) => {
          if (!started) {
            setIsPlaying(false);
            triggerHaptic('error');
            showTransientSkipNotice('No alternate stream available right now. Pick another song.');
          }
        });
        return;
      }

      setIsPlaying(false);
    },
    [
      isVcMode,
      recordPlayedHistory,
      queue,
      tracks,
      shuffle,
      repeatMode,
      autoplayEnabled,
      showTransientSkipNotice,
      selectAndPlayTrack,
      mergeTracks,
      triggerPersonalAutoplay,
    ]
  );

  // Real HTML5 Audio + Web Audio 5-Band EQ engine for native Mini App streaming
  const { isBuffering, streamError, eqActive, seekAudio } = useAudioEngine({
    track: currentTrack,
    isPlaying,
    eq,
    spatialProfile,
    isVcRemoteMode: isVcMode,
    onTimeUpdate: setProgress,
    onTrackEnded: handleTrackAdvance,
    onStreamFailed: handleStreamFailed,
    onPlayStarted: handlePlayStarted,
  });
  seekAudioRef.current = seekAudio;

  const handleNext = useCallback(() => {
    handleTrackAdvance();
  }, [handleTrackAdvance]);

  const handlePrev = useCallback(() => {
    if (currentTrack.id === 'idle') return;
    const activeQueue = queue.length > 0 ? queue : tracks;
    const currentIndex = activeQueue.findIndex((t) => t.id === currentTrack.id);
    const result = getPrevTrackIndex(currentIndex, activeQueue.length, progress, repeatMode);
    if (result.index >= 0 && activeQueue[result.index]) {
      const target = activeQueue[result.index];
      if (target.id === currentTrack.id) {
        setProgress(0);
        seekAudio(0);
      } else {
        selectAndPlayTrack(target.id, target);
      }
    }
  }, [currentTrack, queue, tracks, progress, repeatMode, seekAudio, selectAndPlayTrack]);

  // Persist personal Crate (playlists, liked tracks, recent history + track snapshots) to account-scoped localStorage
  useEffect(() => {
    saveCrateState(
      {
        playlists,
        likedIds,
        recentIds,
        allTracks: tracks,
      },
      undefined,
      crateStorageKey
    );
  }, [playlists, likedIds, recentIds, tracks, crateStorageKey]);

  // Lock-Screen & OS Notification Media Controls (MediaSession API) for personal playback
  useEffect(() => {
    if (isVcMode || currentTrack.id === 'idle') {
      syncMediaSessionMetadata(null);
      syncMediaSessionPlaybackState('none');
      return;
    }
    syncMediaSessionMetadata({
      title: currentTrack.title,
      artist: currentTrack.artist,
      album: currentTrack.album || 'Ondine Music',
      coverUrl: currentTrack.coverUrl,
    });
  }, [isVcMode, currentTrack]);

  useEffect(() => {
    if (isVcMode || currentTrack.id === 'idle') {
      syncMediaSessionPlaybackState('none');
      return;
    }
    syncMediaSessionPlaybackState(isPlaying ? 'playing' : 'paused');
  }, [isVcMode, currentTrack.id, isPlaying]);

  useEffect(() => {
    if (isVcMode || currentTrack.id === 'idle' || currentTrack.duration <= 0) return;
    syncMediaSessionPosition({
      duration: currentTrack.duration,
      position: progress,
      playbackRate: 1,
    });
  }, [isVcMode, currentTrack.id, currentTrack.duration, progress]);

  useEffect(() => {
    if (isVcMode || currentTrack.id === 'idle') return;
    return registerMediaSessionHandlers({
      onPlay: () => setIsPlaying(true),
      onPause: () => setIsPlaying(false),
      onPrev: handlePrev,
      onNext: handleNext,
      onStop: () => {
        setIsPlaying(false);
        setProgress(0);
        seekAudio(0);
      },
      onSeekTo: (seconds) => {
        const clamped = Math.max(0, Math.min(currentTrack.duration || seconds, Math.floor(seconds)));
        setProgress(clamped);
        seekAudio(clamped);
      },
      onSeekBackward: (offset) => {
        const nextPos = Math.max(0, Math.floor(progress - offset));
        setProgress(nextPos);
        seekAudio(nextPos);
      },
      onSeekForward: (offset) => {
        const nextPos = Math.min(currentTrack.duration || progress + offset, Math.floor(progress + offset));
        setProgress(nextPos);
        seekAudio(nextPos);
      },
    });
  }, [isVcMode, currentTrack.id, currentTrack.duration, progress, handlePrev, handleNext, seekAudio]);

  // Load real categorized Home Streaming Feed
  const loadHomeFeed = useCallback(
    async (refresh = false) => {
      setHomeLoading(true);
      try {
        const res = await fetch(
          `/api/music/home${refresh ? `?refresh=1&t=${Date.now()}` : ''}`
        );
        if (!res.ok) return;
        const data = (await res.json()) as {
          sections?: Array<{
            id: string;
            title: string;
            subtitle: string;
            tracks: RemoteSearchPayload[];
          }>;
        };
        const mappedSections: HomeSection[] = (data.sections || []).map((sec) => ({
          id: sec.id,
          title: sec.title,
          subtitle: sec.subtitle,
          tracks: (sec.tracks || []).map((t, idx) => mapRemoteItemToTrack(t, idx)),
        }));
        setHomeSections(mappedSections);
        const flat = mappedSections.flatMap((s) => s.tracks);
        mergeTracks(flat);
      } catch {
        // Keep calm empty state when offline
      } finally {
        setHomeLoading(false);
      }
    },
    [mergeTracks]
  );

  useEffect(() => {
    void loadHomeFeed(false);
  }, [loadHomeFeed]);

  // Hydrate cross-device Cloud Playlists, User Recents (max 10), Per-Group User Recents (max 10), and Group Recents (max 15)
  const syncCloudPlaylists = useCallback(
    async (chatId?: string | null) => {
      try {
        const res = await fetch('/api/playlists/me', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...getPlaylistAuthBody(),
            chatId: chatId || undefined,
          }),
        });
        if (!res.ok) return;
        const data = (await res.json()) as {
          ok?: boolean;
          userRecents?: CloudPlaylistTrack[];
          savedTracks?: CloudPlaylistTrack[];
          groupRecents?: {
            chatId: string;
            groupTitle: string;
            tracks: CloudPlaylistTrack[];
            updatedAt: number;
          } | null;
          groupUserRecents?: {
            chatId: string;
            groupTitle: string;
            tracks: CloudPlaylistTrack[];
            updatedAt: number;
          } | null;
          allGroupRecents?: Array<{
            chatId: string;
            groupTitle: string;
            tracks: CloudPlaylistTrack[];
            updatedAt: number;
          }>;
          allGroupUserRecents?: Array<{
            chatId: string;
            groupTitle: string;
            tracks: CloudPlaylistTrack[];
            updatedAt: number;
          }>;
          customPlaylists?: Array<{
            id: string;
            name: string;
            description: string;
            tracks: CloudPlaylistTrack[];
            createdAt: string;
          }>;
        };

        const collectedTracks: Track[] = [];
        const mapGroupList = (
          list:
            | Array<{
                chatId: string;
                groupTitle: string;
                tracks: CloudPlaylistTrack[];
                updatedAt: number;
              }>
            | undefined,
          maxLen: number
        ) =>
          (list || []).map((entry) => {
            const mapped = (entry.tracks || [])
              .slice(0, maxLen)
              .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
            collectedTracks.push(...mapped);
            return {
              chatId: entry.chatId,
              groupTitle: entry.groupTitle,
              tracks: mapped,
              updatedAt: entry.updatedAt,
            };
          });

        if (data.groupRecents) {
          const mappedGroup = (data.groupRecents.tracks || [])
            .slice(0, 15)
            .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
          collectedTracks.push(...mappedGroup);
          setGroupRecents({
            chatId: data.groupRecents.chatId,
            groupTitle: data.groupRecents.groupTitle,
            tracks: mappedGroup,
            updatedAt: data.groupRecents.updatedAt,
          });
        } else if (!chatId) {
          setGroupRecents(null);
        }

        if (data.groupUserRecents) {
          const mappedGroupUser = (data.groupUserRecents.tracks || [])
            .slice(0, 10)
            .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
          collectedTracks.push(...mappedGroupUser);
          setGroupUserRecents({
            chatId: data.groupUserRecents.chatId,
            groupTitle: data.groupUserRecents.groupTitle,
            tracks: mappedGroupUser,
            updatedAt: data.groupUserRecents.updatedAt,
          });
        } else {
          setGroupUserRecents(null);
        }

        if (Array.isArray(data.allGroupRecents)) {
          setAllGroupRecents(mapGroupList(data.allGroupRecents, 15));
        }
        if (Array.isArray(data.allGroupUserRecents)) {
          setAllGroupUserRecents(mapGroupList(data.allGroupUserRecents, 10));
        }

        if (data.ok) {
          setCloudSynced(true);
          // ALWAYS treat cloud userRecents as authoritative (even when empty []) so all devices stay 100% in sync
          if (Array.isArray(data.userRecents)) {
            const mappedRecents = data.userRecents
              .slice(0, 10)
              .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
            collectedTracks.push(...mappedRecents);
            setRecentIds(mappedRecents.map((t) => t.id));
          }
          // Sync cloud Saved tracks (from Telegram Bot Now Playing ❤️ Save button & other devices)
          if (Array.isArray(data.savedTracks)) {
            const mappedSaved = data.savedTracks
              .slice(0, 200)
              .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
            collectedTracks.push(...mappedSaved);
            setLikedIds(mappedSaved.map((t) => t.id));
          }
          if (Array.isArray(data.customPlaylists)) {
            const mappedCustom: Playlist[] = data.customPlaylists.map((pl) => {
              const plTracks = (pl.tracks || []).map((t, idx) => mapCloudTrackToAppTrack(t, idx));
              collectedTracks.push(...plTracks);
              return {
                id: pl.id,
                name: pl.name,
                description: pl.description,
                trackIds: plTracks.map((t) => t.id),
                createdAt: pl.createdAt,
              };
            });
            setPlaylists(mappedCustom);
          }
        }
        if (collectedTracks.length > 0) {
          mergeTracks(collectedTracks);
        }
      } catch {
        // Offline / fallback to localStorage
      }
    },
    [getPlaylistAuthBody, mapCloudTrackToAppTrack, mergeTracks]
  );

  // Sync on mount, when VC room/track/queue updates, and whenever opening Crate
  const vcTrackSyncSignature = `${vcSession?.currentTrack?.vidid || ''}|${vcSession?.currentTrack?.title || ''}|${vcSession?.queue?.length ?? 0}`;
  useEffect(() => {
    void syncCloudPlaylists(vcSession?.chatId || initialVcChatId);
  }, [syncCloudPlaylists, vcSession?.chatId, initialVcChatId, vcTrackSyncSignature, activeTab]);

  // Keep Crate Recents & Group Recents live-updated while Crate tab is open
  useEffect(() => {
    if (activeTab !== 'crate') return;
    const timer = window.setInterval(() => {
      void syncCloudPlaylists(vcSession?.chatId || initialVcChatId);
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [activeTab, syncCloudPlaylists, vcSession?.chatId, initialVcChatId]);

  // Open shared playlist preview modal when launched with ?pl=<id> or startapp=pl_<id>
  useEffect(() => {
    if (!initialSharedPlaylistId) return;
    let cancelled = false;
    void fetch(`/api/playlists/shared/${encodeURIComponent(initialSharedPlaylistId)}`)
      .then((res) => (res.ok ? res.json() : null))
      .then(
        (
          data: {
            ok?: boolean;
            shared?: {
              id: string;
              token: string;
              kind: PlaylistShareKind;
              name: string;
              ownerName: string;
              tracks: CloudPlaylistTrack[];
            };
            telegramLink?: string;
            playCommand?: string;
          } | null
        ) => {
          if (cancelled || !data?.ok || !data.shared) return;
          const mappedTracks = (data.shared.tracks || []).map((t, idx) =>
            mapCloudTrackToAppTrack(t, idx)
          );
          if (mappedTracks.length > 0) {
            mergeTracks(mappedTracks);
          }
          setIncomingShared({
            id: data.shared.id,
            token: data.shared.token,
            kind: data.shared.kind,
            name: data.shared.name,
            ownerName: data.shared.ownerName,
            tracks: mappedTracks,
            telegramLink: data.telegramLink || '',
            playCommand: data.playCommand || '',
          });
        }
      )
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [initialSharedPlaylistId, mapCloudTrackToAppTrack, mergeTracks]);

  // Live VC room ticker when VC is playing
  useEffect(() => {
    if (!isVcMode || !vcSession?.isPlaying || !vcSession.currentTrack) return;
    const timer = window.setInterval(() => {
      setVcSession((prev) => {
        if (!prev || !prev.isPlaying) return prev;
        const maxDur = prev.duration || prev.currentTrack?.duration || 180;
        return {
          ...prev,
          progress: Math.min(maxDur, prev.progress + Math.max(1, Math.round(prev.speed))),
        };
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [isVcMode, vcSession?.isPlaying, vcSession?.currentTrack, vcSession?.speed]);

  const syncVcStateOnce = useCallback(
    async (chatId: string) => {
      try {
        const res = await fetch('/api/vc/session', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chatId,
            initData: getTelegramInitData() || telegramContext.rawInitData,
          }),
        });
        if (!res.ok) return;
        const data = (await res.json()) as {
          session?: GroupVcSession | null;
          access?: GroupVcAccess;
        };
        if (data.session) {
          setVcSession(data.session);
          if (data.access) {
            setVcAccess(data.access);
          }
        }
      } catch {
        // Transient poll failure; WebSocket or next tick will recover
      }
    },
    [telegramContext.rawInitData]
  );

  const openVcSocket = useCallback((chatId: string) => {
    wsRef.current?.close();
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'subscribe', chatId }));
    };
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data) as {
          event?: string;
          chatId?: string;
          session?: GroupVcSession;
        };
        if (msg.event === 'vc:state' && msg.session && msg.chatId === chatId) {
          setVcSession(msg.session);
        }
      } catch {
        // Ignore malformed ws event
      }
    };
    wsRef.current = ws;
  }, []);

  const connectVcSession = useCallback(
    async (
      chatId: string,
      options?: { openSearchTab?: boolean; forceTabSwitch?: boolean; silentRetry?: boolean }
    ) => {
      setVcConnecting(true);
      setVcControlError(null);
      const attemptOnce = async () => {
        const res = await fetch('/api/vc/session', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chatId,
            initData: getTelegramInitData() || telegramContext.rawInitData,
          }),
        });
        return (await res.json()) as {
          session?: GroupVcSession | null;
          access?: GroupVcAccess;
          error?: string;
        };
      };

      try {
        let data: {
          session?: GroupVcSession | null;
          access?: GroupVcAccess;
          error?: string;
        };
        try {
          data = await attemptOnce();
        } catch {
          if (options?.silentRetry === false) throw new Error('Network error');
          await new Promise((r) => window.setTimeout(r, 900));
          data = await attemptOnce();
        }

        if (data.session) {
          setVcSession(data.session);
          setVcAccess(
            data.access || {
              authorized: false,
              canEnqueue: false,
              role: 'guest',
              reason: 'Unable to verify group admin access.',
            }
          );
          setIsVcMode(true);
          if (options?.forceTabSwitch || !userInteractedTabRef.current) {
            setActiveTab(options?.openSearchTab ? 'currents' : 'stage');
          }
          openVcSocket(chatId);
        } else {
          setVcAccess(
            data.access || {
              authorized: false,
              canEnqueue: false,
              role: 'guest',
              reason: data.error || 'Group VC not active.',
            }
          );
          setVcControlError(data.access?.reason || data.error || 'Group VC not active.');
        }
      } catch {
        setVcControlError('Could not connect to Group VC sync server. Tap Retry to reconnect.');
      } finally {
        setVcConnecting(false);
      }
    },
    [openVcSocket, telegramContext.rawInitData]
  );

  // Auto-open Group VC mode when launched from Telegram group button
  useEffect(() => {
    if (initialVcChatId) {
      void connectVcSession(initialVcChatId, { openSearchTab: initialVcOpensSearch });
    }
    return () => {
      wsRef.current?.close();
    };
  }, [initialVcChatId, initialVcOpensSearch, connectVcSession]);

  // Resilient live VC sync: reconnect dropped WS, poll every 6s, and refresh immediately on tab resume
  useEffect(() => {
    if (!isVcMode || !vcSession?.chatId) return;
    const chatId = vcSession.chatId;

    const pollTimer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void syncVcStateOnce(chatId);
        if (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED) {
          openVcSocket(chatId);
        }
      }
    }, 6000);

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        void syncVcStateOnce(chatId);
        if (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED) {
          openVcSocket(chatId);
        }
      }
    };

    document.addEventListener('visibilitychange', handleVisibility);
    window.addEventListener('focus', handleVisibility);
    return () => {
      window.clearInterval(pollTimer);
      document.removeEventListener('visibilitychange', handleVisibility);
      window.removeEventListener('focus', handleVisibility);
    };
  }, [isVcMode, vcSession?.chatId, openVcSocket, syncVcStateOnce]);

  const handleVcAction = async (
    action: VcActionType,
    payload?: Record<string, unknown>,
    overrideChatId?: string
  ): Promise<boolean> => {
    const targetChatId = overrideChatId || vcSession?.chatId || (isVcMode ? initialVcChatId : null);
    if (!targetChatId) return false;
    setVcControlError(null);
    if (action === 'pause' || action === 'resume') {
      triggerHaptic('playToggle');
    } else if (action === 'skip' || action === 'replay') {
      triggerHaptic('skip');
    } else if (action === 'speed') {
      triggerHaptic('speed');
    } else if (action === 'stop') {
      triggerHaptic('heavy');
    } else if (action === 'autoplay' || action === 'repeat') {
      triggerHaptic('toggle');
    } else {
      triggerHaptic('tap');
    }

    const prevSession = vcSession;
    const isOptimisticQueueMutation =
      action === 'remove_queue' ||
      action === 'reorder_queue' ||
      action === 'enqueue' ||
      action === 'play_next';
    if (prevSession && prevSession.chatId === targetChatId) {
      if (action === 'remove_queue') {
        const rawIdx = payload?.index;
        const idx = rawIdx === undefined || rawIdx === null ? -1 : Number(rawIdx);
        if (Number.isInteger(idx) && idx >= 0 && idx < prevSession.queue.length) {
          setVcSession({
            ...prevSession,
            queue: prevSession.queue.filter((_, i) => i !== idx),
          });
        }
      } else if (action === 'reorder_queue') {
        const fromIndex = Number(payload?.fromIndex ?? -1);
        const toIndex = Number(payload?.toIndex ?? -1);
        if (
          Number.isInteger(fromIndex) &&
          Number.isInteger(toIndex) &&
          fromIndex >= 0 &&
          toIndex >= 0 &&
          fromIndex < prevSession.queue.length &&
          toIndex < prevSession.queue.length &&
          fromIndex !== toIndex
        ) {
          setVcSession({
            ...prevSession,
            queue: reorderQueueItems(prevSession.queue, fromIndex, toIndex),
          });
        }
      } else if ((action === 'enqueue' || action === 'play_next') && prevSession.currentTrack) {
        const rawTrack = payload?.track as
          | {
              vidid?: string;
              title?: string;
              artist?: string;
              duration?: number;
              coverUrl?: string;
              requestedBy?: string;
              streamType?: 'audio' | 'video';
            }
          | undefined;
        if (rawTrack?.title) {
          const optimisticTrack = {
            vidid: String(rawTrack.vidid || `pending-${Date.now()}`),
            title: String(rawTrack.title),
            artist: String(rawTrack.artist || 'YouTube Audio'),
            duration: Number(rawTrack.duration || 0),
            coverUrl: String(rawTrack.coverUrl || ''),
            requestedBy: String(
              rawTrack.requestedBy || vcAccess?.userName || telegramContext.userName || 'Member'
            ),
            streamType: (rawTrack.streamType === 'video' ? 'video' : 'audio') as 'audio' | 'video',
            pending: true,
            downloading: true,
          };
          setVcSession({
            ...prevSession,
            queue:
              action === 'play_next'
                ? [optimisticTrack, ...prevSession.queue]
                : [...prevSession.queue, optimisticTrack],
          });
        }
      }
    }

    try {
      const res = await fetch('/api/vc/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          chatId: targetChatId,
          initData: getTelegramInitData() || telegramContext.rawInitData,
          action,
          payload,
        }),
      });
      const data = (await res.json()) as {
        session?: GroupVcSession;
        access?: GroupVcAccess;
        error?: string;
      };
      if (!res.ok) {
        if (prevSession && isOptimisticQueueMutation) {
          setVcSession(prevSession);
        }
        if (data.access) {
          setVcAccess(data.access);
        }
        setVcControlError(data.error || 'Action denied for non-admins.');
        return false;
      }
      if (data.session) {
        setVcSession(data.session);
      }
      if (data.access) {
        setVcAccess(data.access);
      }
      setIsVcMode(true);
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        openVcSocket(targetChatId);
      }
      return true;
    } catch {
      if (prevSession && isOptimisticQueueMutation) {
        setVcSession(prevSession);
      }
      setVcControlError('Failed to send Group VC control command.');
      return false;
    }
  };

  const handleSearchRemote = async (query: string) => {
    const q = query.trim();
    if (!q) return;
    setRemoteSearching(true);
    setRemoteError(null);
    try {
      const res = await fetch(`/api/music/search?q=${encodeURIComponent(q)}`);
      if (!res.ok) throw new Error('Search request failed');
      const data = (await res.json()) as {
        tracks?: RemoteSearchPayload[];
        winningSource?: string;
      };
      const mapped = (data.tracks || []).map((item, idx) => mapRemoteItemToTrack(item, idx));
      setRemoteTracks(mapped);
      setRemoteSource(data.winningSource || null);
      mergeTracks(mapped);
      if (mapped.length === 0) {
        setRemoteError('No online streams matched that query or link. Try another song name.');
      }
    } catch {
      setRemoteError('Music search is temporarily unavailable. Please try again.');
    } finally {
      setRemoteSearching(false);
    }
  };

  const handlePlayRemoteTrack = (remoteTrack: Track) => {
    userInteractedTabRef.current = true;
    mergeTracks([remoteTrack]);
    setIsVcMode(false);
    selectAndPlayTrack(remoteTrack.id, remoteTrack);
    setActiveTab('stage');
  };

  const buildVcPayloadTrack = (track: Track, streamType: VcStreamType = vcStreamType) => ({
    track: {
      vidid: track.vidid || track.id,
      title: track.title,
      artist: track.artist,
      duration: track.duration,
      coverUrl: track.coverUrl,
      requestedBy: vcAccess?.userName || telegramContext.userName || 'Group Member',
      streamType,
    },
  });

  const handleEnqueueToVc = async (remoteTrack: Track, streamType?: VcStreamType) => {
    const targetChatId = vcSession?.chatId || (isVcMode ? initialVcChatId : null);
    if (!targetChatId) return;
    if (vcAccess && !vcAccess.authorized && !vcAccess.canEnqueue) {
      setVcControlError(
        vcAccess.reason || 'Open this Mini App from your Telegram group to add songs to the queue.'
      );
      return;
    }
    userInteractedTabRef.current = true;
    setIsVcMode(true);
    setVcDispatchingTrackId(remoteTrack.id);
    try {
      const ok = await handleVcAction(
        'enqueue',
        buildVcPayloadTrack(remoteTrack, streamType ?? vcStreamType),
        targetChatId
      );
      if (ok) {
        setRemoteTracks([]);
        setSearchQuery('');
        setActiveTab('stage');
      }
    } finally {
      setVcDispatchingTrackId(null);
    }
  };

  const handlePlayNowInVc = async (remoteTrack: Track, streamType?: VcStreamType) => {
    const targetChatId = vcSession?.chatId || (isVcMode ? initialVcChatId : null);
    if (!targetChatId || !vcAccess?.authorized) return;
    userInteractedTabRef.current = true;
    setIsVcMode(true);
    setVcDispatchingTrackId(remoteTrack.id);
    try {
      const ok = await handleVcAction(
        'play',
        buildVcPayloadTrack(remoteTrack, streamType ?? vcStreamType),
        targetChatId
      );
      if (ok) {
        setRemoteTracks([]);
        setSearchQuery('');
        setActiveTab('stage');
      }
    } finally {
      setVcDispatchingTrackId(null);
    }
  };

  const handleToggleLike = (trackId: string) => {
    if (trackId === 'idle') return;
    triggerHaptic('like');
    const foundTrack =
      tracks.find((t) => t.id === trackId) ||
      remoteTracks.find((t) => t.id === trackId) ||
      homeSections.flatMap((s) => s.tracks).find((t) => t.id === trackId) ||
      (currentTrack.id === trackId ? currentTrack : undefined);
    if (foundTrack) {
      mergeTracks([foundTrack]);
    }
    setLikedIds((prev) => toggleItemInList(prev, trackId));

    if (!cloudSynced && !telegramContext.rawInitData) return;

    void fetch('/api/playlists/saved/toggle', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...getPlaylistAuthBody(),
        trackId,
        track: foundTrack ? toCloudTrackPayload(foundTrack) : undefined,
      }),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { ok?: boolean; savedTracks?: CloudPlaylistTrack[] } | null) => {
        if (!data?.ok || !Array.isArray(data.savedTracks)) return;
        setCloudSynced(true);
        const mappedSaved = data.savedTracks
          .slice(0, 200)
          .map((t, idx) => mapCloudTrackToAppTrack(t, idx));
        if (mappedSaved.length > 0) {
          mergeTracks(mappedSaved);
        }
        setLikedIds(mappedSaved.map((t) => t.id));
      })
      .catch(() => {});
  };

  const handleAddToQueue = (track: Track) => {
    mergeTracks([track]);
    setQueueIds((prev) => (prev.includes(track.id) ? prev : [...prev, track.id]));
  };

  const handleRemoveFromQueue = (trackId: string) => {
    setQueueIds((prev) => {
      const updated = prev.filter((id) => id !== trackId);
      if (trackId === currentTrack.id && updated.length > 0) {
        setCurrentTrackId(updated[0]);
        setProgress(0);
      }
      return updated;
    });
  };

  const handleReorderQueue = (fromIndex: number, toIndex: number) => {
    setQueueIds((prev) => reorderQueueItems(prev, fromIndex, toIndex));
  };

  const handleCycleRepeat = () => {
    setRepeatMode((prev) => (prev === 'off' ? 'all' : prev === 'all' ? 'one' : 'off'));
  };

  const handleCreatePlaylist = (name: string) => {
    const seedTrack = currentTrack.id === 'idle' ? null : currentTrack;
    const optimistic = createPlaylistItem(name, seedTrack ? [seedTrack.id] : []);
    setPlaylists((prev) => [optimistic, ...prev]);

    if (!cloudSynced && !telegramContext.rawInitData) return;

    void fetch('/api/playlists/custom', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...getPlaylistAuthBody(), name }),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then(async (data: { ok?: boolean; playlist?: { id: string; name: string; description: string; createdAt: string } } | null) => {
        if (!data?.ok || !data.playlist) return;
        const serverId = data.playlist.id;
        setCloudSynced(true);
        setPlaylists((prev) =>
          prev.map((p) => (p.id === optimistic.id ? { ...p, id: serverId, createdAt: data.playlist!.createdAt } : p))
        );
        if (seedTrack) {
          await fetch(`/api/playlists/custom/${encodeURIComponent(serverId)}/tracks`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              ...getPlaylistAuthBody(),
              track: toCloudTrackPayload(seedTrack),
            }),
          }).catch(() => {});
        }
      })
      .catch(() => {});
  };

  const handleCreatePlaylistWithTrack = (name: string, track: Track) => {
    mergeTracks([track]);
    const optimistic = createPlaylistItem(name, [track.id]);
    setPlaylists((prev) => [optimistic, ...prev]);

    if (!cloudSynced && !telegramContext.rawInitData) return;

    void fetch('/api/playlists/custom', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...getPlaylistAuthBody(), name }),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then(async (data: { ok?: boolean; playlist?: { id: string; createdAt: string } } | null) => {
        if (!data?.ok || !data.playlist) return;
        const serverId = data.playlist.id;
        setCloudSynced(true);
        setPlaylists((prev) =>
          prev.map((p) => (p.id === optimistic.id ? { ...p, id: serverId, createdAt: data.playlist!.createdAt } : p))
        );
        await fetch(`/api/playlists/custom/${encodeURIComponent(serverId)}/tracks`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...getPlaylistAuthBody(),
            track: toCloudTrackPayload(track),
          }),
        }).catch(() => {});
      })
      .catch(() => {});
  };

  const handleAddTrackToPlaylist = (playlistId: string, track: Track) => {
    mergeTracks([track]);
    setPlaylists((prev) => addTrackToPlaylist(prev, playlistId, track.id));
    if (!cloudSynced && !telegramContext.rawInitData) return;
    void fetch(`/api/playlists/custom/${encodeURIComponent(playlistId)}/tracks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...getPlaylistAuthBody(),
        track: toCloudTrackPayload(track),
      }),
    }).catch(() => {});
  };

  const handleAddCurrentToPlaylist = (playlistId: string) => {
    if (currentTrack.id === 'idle') return;
    handleAddTrackToPlaylist(playlistId, currentTrack);
  };

  const handleRemoveFromPlaylist = (playlistId: string, trackId: string) => {
    setPlaylists((prev) => removeTrackFromPlaylist(prev, playlistId, trackId));
    if (!cloudSynced && !telegramContext.rawInitData) return;
    void fetch(
      `/api/playlists/custom/${encodeURIComponent(playlistId)}/tracks/${encodeURIComponent(trackId)}`,
      {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(getPlaylistAuthBody()),
      }
    ).catch(() => {});
  };

  const handleDeletePlaylist = (playlistId: string) => {
    setPlaylists((prev) => deletePlaylistById(prev, playlistId));
    if (!cloudSynced && !telegramContext.rawInitData) return;
    void fetch(`/api/playlists/custom/${encodeURIComponent(playlistId)}`, {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(getPlaylistAuthBody()),
    }).catch(() => {});
  };

  const handleOpenPlaylistPicker = (track: Track) => {
    if (!track || track.id === 'idle') return;
    mergeTracks([track]);
    setPlaylistPickerTrack(track);
  };

  const handlePlayTracksList = (list: Track[]) => {
    if (list.length === 0) return;
    mergeTracks(list);
    userInteractedTabRef.current = true;
    setIsVcMode(false);
    setQueueIds(list.map((t) => t.id));
    selectAndPlayTrack(list[0].id, list[0]);
    setActiveTab('stage');
  };

  const handlePlayPlaylist = (playlist: Playlist) => {
    const validTracks = playlist.trackIds
      .map((id) => trackMap.get(id))
      .filter((t): t is Track => Boolean(t));
    handlePlayTracksList(validTracks);
  };

  const handleQueueTracksToVc = async (list: Track[], playlistName: string) => {
    const targetChatId = vcSession?.chatId || (isVcMode ? initialVcChatId : null);
    if (!targetChatId || list.length === 0) return;
    userInteractedTabRef.current = true;
    setIsVcMode(true);
    const ok = await handleVcAction(
      'enqueue_playlist',
      {
        playlistName,
        tracks: list.slice(0, 50).map((t) => ({
          vidid: t.vidid || t.id.replace(/^yt-/, ''),
          title: t.title,
          artist: t.artist,
          duration: t.duration,
          coverUrl: t.coverUrl,
          requestedBy: vcAccess?.userName || telegramContext.userName || 'Group Member',
          streamType: vcStreamType,
        })),
      },
      targetChatId
    );
    if (ok) {
      setActiveTab('stage');
      void syncCloudPlaylists(targetChatId);
    }
  };

  const handleSharePlaylist = async (params: {
    kind: PlaylistShareKind;
    name: string;
    playlistId?: string;
    chatId?: string;
    tracks: Track[];
  }) => {
    setShareModalState({
      loading: true,
      error: null,
      kind: params.kind,
      name: params.name,
      trackCount: params.tracks.length,
      telegramLink: '',
      miniAppLink: '',
      playCommand: '',
    });

    try {
      const shareChatId =
        params.chatId ||
        (params.kind === 'group_recents' || params.kind === 'group_user_recents'
          ? activeVcChatId || groupRecents?.chatId
          : undefined);
      const res = await fetch('/api/playlists/share', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...getPlaylistAuthBody(),
          kind: params.kind,
          playlistId: params.playlistId,
          chatId: shareChatId,
          name: params.name,
          tracks: params.tracks.map(toCloudTrackPayload),
        }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        error?: string;
        shared?: { name: string; tracks: CloudPlaylistTrack[] };
        telegramLink?: string;
        miniAppLink?: string;
        playCommand?: string;
      };
      if (!res.ok || !data.ok) {
        setShareModalState((prev) =>
          prev
            ? {
                ...prev,
                loading: false,
                error: data.error || 'Could not generate a share link right now.',
              }
            : null
        );
        return;
      }
      setShareModalState({
        loading: false,
        error: null,
        kind: params.kind,
        name: data.shared?.name || params.name,
        trackCount: data.shared?.tracks?.length || params.tracks.length,
        telegramLink: data.telegramLink || '',
        miniAppLink: data.miniAppLink || '',
        playCommand: data.playCommand || '',
      });
    } catch {
      setShareModalState((prev) =>
        prev
          ? {
              ...prev,
              loading: false,
              error: 'Network error while generating share link. Please try again.',
            }
          : null
      );
    }
  };

  const handleSelectEqPreset = (preset: Exclude<EqPresetName, 'Custom'>) => {
    setEq((prev) => ({
      ...prev,
      preset,
      bands: getEqPresetBands(preset),
    }));
  };

  const handleChangeEqBand = (index: number, gain: number) => {
    setEq((prev) => {
      const nextBands = [...prev.bands];
      nextBands[index] = clampEqGain(gain);
      return {
        ...prev,
        preset: 'Custom',
        bands: nextBands,
      };
    });
  };

  const handleResetEq = () => {
    setEq({
      preset: 'Flat',
      bands: getEqPresetBands('Flat'),
      preamp: 0,
      bassBoost: 0,
      stereoWidth: 50,
    });
  };

  const handleSelectTab = (tab: AppTab) => {
    userInteractedTabRef.current = true;
    triggerHaptic('selection');
    if (activeTab === 'about' && tab !== 'about') {
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
    setActiveTab(tab);
  };

  const canSendToVc = Boolean(
    isVcMode &&
      (vcSession
        ? vcAccess?.authorized || vcAccess?.canEnqueue
        : Boolean(initialVcChatId) && (!vcAccess || vcAccess.authorized || vcAccess.canEnqueue))
  );
  const canForcePlayInVc = Boolean(isVcMode && vcSession && vcAccess?.authorized);
  const canQueuePlaylistToVc = Boolean(isVcMode && vcAccess?.authorized);
  const activeVcChatId = vcSession?.chatId || initialVcChatId;

  const activeDisplayTrack = useMemo(() => {
    if (isVcMode && vcSession?.currentTrack) {
      return {
        hasTrack: true,
        title: vcSession.currentTrack.title,
        artist: vcSession.currentTrack.artist,
        coverUrl: vcSession.currentTrack.coverUrl || '',
        isPlaying: Boolean(vcSession.isPlaying),
      };
    }
    if (!isVcMode && currentTrack.id !== 'idle') {
      return {
        hasTrack: true,
        title: currentTrack.title,
        artist: currentTrack.artist,
        coverUrl: currentTrack.coverUrl || '',
        isPlaying,
      };
    }
    return {
      hasTrack: false,
      title: currentTrack.title,
      artist: currentTrack.artist,
      coverUrl: '',
      isPlaying: false,
    };
  }, [isVcMode, vcSession, currentTrack, isPlaying]);

  const canControlActivePlayback = !isVcMode || Boolean(vcAccess?.authorized);

  return (
    <MotionConfig reducedMotion="user">
      <div
        data-playback-state={activeDisplayTrack.isPlaying ? 'playing' : 'paused'}
        data-active-tab={activeTab}
        data-eq-state={eqActive ? 'active' : 'standby'}
        data-vc-mode={isVcMode ? 'group' : 'personal'}
        className="min-h-screen relative flex flex-col bg-[#06080e] text-slate-100 overflow-x-hidden"
      >
        <AmbientBackdrop
          coverUrl={activeDisplayTrack.coverUrl}
          primaryColor={currentTrack.palette.primary}
          secondaryColor={currentTrack.palette.secondary}
          isPlaying={activeDisplayTrack.isPlaying}
        />

        <WaterWaveCanvas rippleRgb={currentTrack.palette.rippleRgb} />

        <TopBar activeTab={activeTab} onSelectTab={handleSelectTab} isVcMode={isVcMode} />

        <main className="relative z-10 flex-1 mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8 pt-5 sm:pt-8 pb-24 md:pb-12">
          {activeTab === 'currents' && (
            <CurrentsView
              homeSections={homeSections}
              homeLoading={homeLoading}
              tracks={tracks}
              remoteTracks={remoteTracks}
              remoteSource={remoteSource}
              remoteSearching={remoteSearching}
              remoteError={remoteError}
              searchQuery={searchQuery}
              currentTrack={currentTrack}
              isPlaying={isPlaying}
              likedIds={likedIds}
              queueIds={queueIds}
              canSendToVc={canSendToVc}
              canForcePlayInVc={canForcePlayInVc}
              vcGroupTitle={vcSession?.groupTitle}
              vcSession={vcSession}
              vcAccess={vcAccess}
              isVcMode={isVcMode}
              vcConnecting={vcConnecting}
              vcControlError={vcControlError}
              vcDispatchingTrackId={vcDispatchingTrackId}
              vcStreamType={vcStreamType}
              hasConnectedVcSession={Boolean(activeVcChatId)}
              onChangeVcStreamType={setVcStreamType}
              onSearchChange={setSearchQuery}
              onSearchRemote={handleSearchRemote}
              onRefreshHome={() => void loadHomeFeed(true)}
              onPlayTrack={(id) => {
                userInteractedTabRef.current = true;
                setIsVcMode(false);
                selectAndPlayTrack(id);
                setActiveTab('stage');
              }}
              onPlayRemoteTrack={handlePlayRemoteTrack}
              onEnqueueToVc={(track, streamType) => void handleEnqueueToVc(track, streamType)}
              onPlayNowInVc={(track, streamType) => void handlePlayNowInVc(track, streamType)}
              onRetryVcConnect={() => {
                if (activeVcChatId) {
                  void connectVcSession(activeVcChatId, {
                    openSearchTab: true,
                    forceTabSwitch: false,
                  });
                }
              }}
              onReconnectVc={() => {
                if (activeVcChatId) {
                  setIsVcMode(true);
                  if (!vcSession) {
                    void connectVcSession(activeVcChatId, {
                      openSearchTab: true,
                      forceTabSwitch: false,
                    });
                  }
                }
              }}
              onTogglePlay={() => setIsPlaying((p) => !p)}
              onAddToQueue={handleAddToQueue}
              onToggleLike={handleToggleLike}
              onOpenPlaylistPicker={handleOpenPlaylistPicker}
              onOpenStage={() => handleSelectTab('stage')}
            />
          )}

          {activeTab === 'stage' && (
            <SoundstageView
              currentTrack={currentTrack}
              isPlaying={isPlaying}
              progress={progress}
              isBuffering={isBuffering}
              streamError={streamError}
              autoSkipNotice={autoSkipNotice}
              shuffle={shuffle}
              repeatMode={repeatMode}
              autoplayEnabled={autoplayEnabled}
              spatialProfile={spatialProfile}
              eqPreset={eq.preset}
              likedIds={likedIds}
              queue={queue}
              vcSession={vcSession}
              vcAccess={vcAccess}
              isVcMode={isVcMode}
              vcStreamType={vcStreamType}
              vcControlError={vcControlError}
              onChangeVcStreamType={setVcStreamType}
              onExitVcMode={() => {
                userInteractedTabRef.current = true;
                setIsVcMode(false);
                setActiveTab('currents');
              }}
              onRetryVcAccess={() => {
                if (activeVcChatId) {
                  void connectVcSession(activeVcChatId, { forceTabSwitch: false });
                }
              }}
              onVcAction={(action, payload) => {
                void handleVcAction(action, payload);
              }}
              onTogglePlay={() => setIsPlaying((p) => !p)}
              onNext={handleNext}
              onPrev={handlePrev}
              onSeek={(sec) => {
                setProgress(sec);
                seekAudio(sec);
              }}
              onToggleShuffle={() => setShuffle((s) => !s)}
              onCycleRepeat={handleCycleRepeat}
              onToggleAutoplay={() => setAutoplayEnabled((a) => !a)}
              onChangeSpatial={setSpatialProfile}
              onToggleLike={handleToggleLike}
              onPlayTrack={(id) => selectAndPlayTrack(id)}
              onRemoveFromQueue={handleRemoveFromQueue}
              onReorderQueue={handleReorderQueue}
              onOpenCurrents={() => handleSelectTab('currents')}
              onOpenLyrics={() => handleSelectTab('wave')}
              onOpenEq={() => handleSelectTab('eq')}
              onOpenPlaylistPicker={handleOpenPlaylistPicker}
            />
          )}

          {activeTab === 'eq' && (
            <EqualizerView
              currentTrack={currentTrack}
              isPlaying={isPlaying}
              eq={eq}
              isVcMode={isVcMode}
              onSelectPreset={handleSelectEqPreset}
              onChangeBand={handleChangeEqBand}
              onChangePreamp={(preamp) => setEq((prev) => ({ ...prev, preamp }))}
              onChangeBassBoost={(bassBoost) => setEq((prev) => ({ ...prev, bassBoost }))}
              onChangeStereoWidth={(stereoWidth) => setEq((prev) => ({ ...prev, stereoWidth }))}
              onResetEq={handleResetEq}
              onTogglePlay={() => setIsPlaying((p) => !p)}
            />
          )}

          {activeTab === 'crate' && (
            <CrateView
              tracks={tracks}
              likedIds={likedIds}
              playlists={playlists}
              recentIds={recentIds}
              groupRecents={groupRecents}
              groupUserRecents={groupUserRecents}
              allGroupRecents={allGroupRecents}
              allGroupUserRecents={allGroupUserRecents}
              activeVcChatId={activeVcChatId}
              activeGroupTitle={vcSession?.groupTitle || groupRecents?.groupTitle || null}
              currentTrack={currentTrack}
              isVcMode={isVcMode}
              canQueuePlaylistToVc={canQueuePlaylistToVc}
              isTelegramEnv={telegramContext.isTelegramEnv}
              cloudSynced={cloudSynced}
              onPlayTrack={(id) => {
                userInteractedTabRef.current = true;
                setIsVcMode(false);
                selectAndPlayTrack(id);
                setActiveTab('stage');
              }}
              onPlayTracks={handlePlayTracksList}
              onPlayPlaylist={handlePlayPlaylist}
              onQueueTracksToVc={(list, label) => {
                void handleQueueTracksToVc(list, label);
              }}
              onSharePlaylist={(params) => {
                void handleSharePlaylist(params);
              }}
              onCreatePlaylist={handleCreatePlaylist}
              onAddCurrentToPlaylist={handleAddCurrentToPlaylist}
              onRemoveFromPlaylist={handleRemoveFromPlaylist}
              onDeletePlaylist={handleDeletePlaylist}
              onOpenPlaylistPicker={handleOpenPlaylistPicker}
              onToggleLike={handleToggleLike}
            />
          )}

          {activeTab === 'wave' && (
            <WaveSurfaceView
              currentTrack={currentTrack}
              progress={progress}
              isPlaying={isPlaying}
              isVcMode={isVcMode}
              vcSession={vcSession}
              vcAccess={vcAccess}
              onVcAction={(action, payload) => {
                void handleVcAction(action, payload);
              }}
              onSeek={(sec) => {
                setProgress(sec);
                seekAudio(sec);
              }}
              onTogglePlay={() => setIsPlaying((p) => !p)}
            />
          )}

          {activeTab === 'about' && (
            <AboutDeveloperView onBack={() => handleSelectTab(isVcMode ? 'stage' : 'currents')} />
          )}
        </main>

        {/* Subtle Corner Trigger for About Ondine & Developer */}
        {activeTab !== 'about' && (
          <button
            type="button"
            data-testid="open-about-btn"
            aria-label="About Ondine & Developer"
            title="About Ondine"
            onClick={() => handleSelectTab('about')}
            className={`fixed right-3.5 md:right-6 z-30 h-11 w-11 min-h-[44px] min-w-[44px] rounded-full liquid-capsule flex items-center justify-center text-slate-300 hover:text-white cursor-pointer liquid-press focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
              activeDisplayTrack.hasTrack && activeTab !== 'stage' && activeTab !== 'wave'
                ? 'bottom-[144px] md:bottom-6'
                : 'bottom-[76px] md:bottom-6'
            }`}
          >
            <Info className="h-4.5 w-4.5" aria-hidden="true" />
          </button>
        )}

        {activeDisplayTrack.hasTrack &&
          activeTab !== 'stage' &&
          activeTab !== 'wave' &&
          activeTab !== 'about' && (
          <FloatingMiniPlayer
            title={activeDisplayTrack.title}
            artist={activeDisplayTrack.artist}
            coverUrl={activeDisplayTrack.coverUrl}
            isPlaying={activeDisplayTrack.isPlaying}
            isVcMode={isVcMode}
            groupTitle={vcSession?.groupTitle}
            canControl={canControlActivePlayback}
            onTogglePlay={() => {
              if (!canControlActivePlayback) return;
              triggerHaptic('playToggle');
              if (isVcMode && vcSession) {
                void handleVcAction(activeDisplayTrack.isPlaying ? 'pause' : 'resume');
              } else {
                setIsPlaying((p) => !p);
              }
            }}
            onOpenStage={() => handleSelectTab('stage')}
            onOpenLyrics={() => handleSelectTab('wave')}
          />
        )}

        <PlaylistPickerModal
          track={playlistPickerTrack}
          playlists={playlists}
          onClose={() => setPlaylistPickerTrack(null)}
          onAddTrackToPlaylist={handleAddTrackToPlaylist}
          onCreatePlaylistWithTrack={handleCreatePlaylistWithTrack}
        />

        <SharePlaylistModal
          state={shareModalState}
          isTelegramEnv={telegramContext.isTelegramEnv}
          onClose={() => setShareModalState(null)}
        />

        <IncomingSharedPlaylistModal
          shared={incomingShared}
          canQueueToVc={canQueuePlaylistToVc}
          onClose={() => setIncomingShared(null)}
          onPlayPersonal={(shared) => {
            setIncomingShared(null);
            handlePlayTracksList(shared.tracks);
          }}
          onQueueToVc={(shared) => {
            setIncomingShared(null);
            void handleQueueTracksToVc(shared.tracks, shared.name);
          }}
        />

        <MobileDock activeTab={activeTab} onSelectTab={handleSelectTab} />
      </div>
    </MotionConfig>
  );
}
