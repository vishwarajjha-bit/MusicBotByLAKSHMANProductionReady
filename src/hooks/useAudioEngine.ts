import { useCallback, useEffect, useRef, useState } from 'react';
import type { EqSettings, SpatialProfile, Track } from '../types/music';
import { computeEqDspParams } from '../utils/playerLogic';

const BAND_CENTER_FREQS = [60, 230, 910, 3600, 14000];

interface UseAudioEngineOptions {
  track: Track;
  isPlaying: boolean;
  eq: EqSettings;
  spatialProfile: SpatialProfile;
  isVcRemoteMode: boolean;
  onTimeUpdate: (seconds: number) => void;
  onTrackEnded: () => void;
  onStreamFailed?: (track: Track) => void;
  onPlayStarted?: (track: Track) => void;
}

interface StereoMatrixNodes {
  ll: GainNode;
  rl: GainNode;
  rr: GainNode;
  lr: GainNode;
}

const STREAM_STALL_TIMEOUT_MS = 14_000;

export function useAudioEngine({
  track,
  isPlaying,
  eq,
  spatialProfile,
  isVcRemoteMode,
  onTimeUpdate,
  onTrackEnded,
  onStreamFailed,
  onPlayStarted,
}: UseAudioEngineOptions) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const preampRef = useRef<GainNode | null>(null);
  const bassShelfRef = useRef<BiquadFilterNode | null>(null);
  const filtersRef = useRef<BiquadFilterNode[]>([]);
  const stereoMatrixRef = useRef<StereoMatrixNodes | null>(null);
  const sourceAttachedRef = useRef<boolean>(false);

  const [isBuffering, setIsBuffering] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [eqActive, setEqActive] = useState(false);

  const onTimeUpdateRef = useRef(onTimeUpdate);
  const onTrackEndedRef = useRef(onTrackEnded);
  const onStreamFailedRef = useRef(onStreamFailed);
  const onPlayStartedRef = useRef(onPlayStarted);
  onTimeUpdateRef.current = onTimeUpdate;
  onTrackEndedRef.current = onTrackEnded;
  onStreamFailedRef.current = onStreamFailed;
  onPlayStartedRef.current = onPlayStarted;

  const latestTrackRef = useRef<Track>(track);
  const latestEqRef = useRef<EqSettings>(eq);
  const latestSpatialRef = useRef<SpatialProfile>(spatialProfile);
  const isVcRemoteModeRef = useRef<boolean>(isVcRemoteMode);
  const isPlayingRef = useRef<boolean>(isPlaying);
  latestTrackRef.current = track;
  latestEqRef.current = eq;
  latestSpatialRef.current = spatialProfile;
  isVcRemoteModeRef.current = isVcRemoteMode;
  isPlayingRef.current = isPlaying;

  const hasAudioUrl = Boolean(track.streamUrl);

  const activeStreamUrlRef = useRef<string>('');
  const retriedTrackRef = useRef<string>('');
  const reportedFailureRef = useRef<string>('');
  const startedTrackRef = useRef<string>('');
  activeStreamUrlRef.current = track.streamUrl || '';

  const retryOrFailCurrentTrack = useCallback((audio: HTMLAudioElement) => {
    if (isVcRemoteModeRef.current) return;
    const activeTrack = latestTrackRef.current;
    const currentId = audio.getAttribute('data-track-id') || activeTrack.id || '';
    const baseUrl = activeStreamUrlRef.current;

    if (!currentId || currentId === 'idle' || !baseUrl) {
      setIsBuffering(false);
      return;
    }

    if (retriedTrackRef.current !== currentId) {
      retriedTrackRef.current = currentId;
      const sep = baseUrl.includes('?') ? '&' : '?';
      audio.src = `${baseUrl}${sep}retry=${Date.now()}&fresh=1`;
      audio.load();
      if (isPlayingRef.current) {
        setIsBuffering(true);
        void audio.play().catch(() => {});
      }
      return;
    }

    setIsBuffering(false);
    audio.removeAttribute('data-track-id');
    if (reportedFailureRef.current === currentId) return;
    reportedFailureRef.current = currentId;

    if (onStreamFailedRef.current) {
      setStreamError(null);
      onStreamFailedRef.current(activeTrack);
    } else if (audio.src) {
      setStreamError('Unable to stream this track right now. Tap play to retry or pick another song.');
    }
  }, []);

  const applyEqNodes = useCallback((immediate = false) => {
    const ctx = ctxRef.current;
    if (!ctx) return;
    const params = computeEqDspParams(latestEqRef.current, latestSpatialRef.current);
    const now = ctx.currentTime;
    const tc = immediate ? 0.005 : 0.03;

    if (preampRef.current) {
      preampRef.current.gain.setTargetAtTime(params.preampLinear, now, tc);
    }

    if (bassShelfRef.current) {
      bassShelfRef.current.gain.setTargetAtTime(params.subBassGainDb, now, tc);
    }

    filtersRef.current.forEach((filter, idx) => {
      const gain = params.bandGainsDb[idx] ?? 0;
      filter.gain.setTargetAtTime(gain, now, tc);
    });

    if (stereoMatrixRef.current) {
      const { ll, rl, rr, lr } = stereoMatrixRef.current;
      ll.gain.setTargetAtTime(params.directGain, now, tc);
      rr.gain.setTargetAtTime(params.directGain, now, tc);
      rl.gain.setTargetAtTime(params.crossGain, now, tc);
      lr.gain.setTargetAtTime(params.crossGain, now, tc);
    }
  }, []);

  // Build Web Audio 5-band + Mid/Side Stereo Width + Limiter chain
  const ensureAudioGraph = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (ctxRef.current) {
      if (ctxRef.current.state === 'suspended') {
        void ctxRef.current.resume().catch(() => {});
      }
      applyEqNodes(false);
      return;
    }

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx || sourceAttachedRef.current) return;

    try {
      const ctx = new AudioCtx();
      const source = ctx.createMediaElementSource(audio);
      sourceAttachedRef.current = true;

      const preamp = ctx.createGain();
      const bassShelf = ctx.createBiquadFilter();
      bassShelf.type = 'lowshelf';
      bassShelf.frequency.value = 110;

      const filters = BAND_CENTER_FREQS.map((freq, idx) => {
        const f = ctx.createBiquadFilter();
        f.type =
          idx === 0
            ? 'lowshelf'
            : idx === BAND_CENTER_FREQS.length - 1
              ? 'highshelf'
              : 'peaking';
        f.frequency.value = freq;
        f.Q.value = 1.1;
        return f;
      });

      // Mid/Side Stereo Width Matrix: Splitter -> [ll, rl, lr, rr] -> Merger
      const splitter = ctx.createChannelSplitter(2);
      const merger = ctx.createChannelMerger(2);
      const ll = ctx.createGain();
      const rl = ctx.createGain();
      const lr = ctx.createGain();
      const rr = ctx.createGain();

      // Master safety limiter prevents digital clipping at high EQ/Preamp boosts
      const limiter = ctx.createDynamicsCompressor();
      limiter.threshold.value = -1.5;
      limiter.knee.value = 6;
      limiter.ratio.value = 6;
      limiter.attack.value = 0.003;
      limiter.release.value = 0.12;

      source.connect(preamp);
      preamp.connect(bassShelf);
      let node: AudioNode = bassShelf;
      for (const f of filters) {
        node.connect(f);
        node = f;
      }

      node.connect(splitter);
      splitter.connect(ll, 0);
      splitter.connect(rl, 1);
      splitter.connect(lr, 0);
      splitter.connect(rr, 1);

      ll.connect(merger, 0, 0);
      rl.connect(merger, 0, 0);
      lr.connect(merger, 0, 1);
      rr.connect(merger, 0, 1);

      merger.connect(limiter);
      limiter.connect(ctx.destination);

      ctxRef.current = ctx;
      preampRef.current = preamp;
      bassShelfRef.current = bassShelf;
      filtersRef.current = filters;
      stereoMatrixRef.current = { ll, rl, rr, lr };

      // Apply initial EQ/Spatial settings immediately so frame 0 matches active preset
      applyEqNodes(true);
      setEqActive(true);
      if (ctx.state === 'suspended') {
        void ctx.resume().catch(() => {});
      }
    } catch {
      // Fallback cleanly to native <audio> playback if Web Audio fails
      setEqActive(false);
    }
  }, [applyEqNodes]);

  // Initialize hidden <audio> element once
  useEffect(() => {
    const audio = new Audio();
    audio.crossOrigin = 'anonymous';
    audio.preload = 'metadata';
    audioRef.current = audio;

    const handleTime = () => {
      onTimeUpdateRef.current(Math.floor(audio.currentTime || 0));
    };
    const handleEnded = () => {
      setIsBuffering(false);
      onTrackEndedRef.current();
    };
    const handleWaiting = () => setIsBuffering(true);
    const handleCanPlay = () => {
      setIsBuffering(false);
      setStreamError(null);
    };
    const handlePlaying = () => {
      setIsBuffering(false);
      setStreamError(null);
      const activeTrack = latestTrackRef.current;
      if (activeTrack.id !== 'idle' && startedTrackRef.current !== activeTrack.id) {
        startedTrackRef.current = activeTrack.id;
        onPlayStartedRef.current?.(activeTrack);
      }
    };
    const handleError = () => {
      retryOrFailCurrentTrack(audio);
    };

    audio.addEventListener('timeupdate', handleTime);
    audio.addEventListener('ended', handleEnded);
    audio.addEventListener('waiting', handleWaiting);
    audio.addEventListener('canplay', handleCanPlay);
    audio.addEventListener('playing', handlePlaying);
    audio.addEventListener('error', handleError);

    return () => {
      audio.pause();
      audio.removeEventListener('timeupdate', handleTime);
      audio.removeEventListener('ended', handleEnded);
      audio.removeEventListener('waiting', handleWaiting);
      audio.removeEventListener('canplay', handleCanPlay);
      audio.removeEventListener('playing', handlePlaying);
      audio.removeEventListener('error', handleError);
      ctxRef.current?.close().catch(() => {});
    };
  }, [retryOrFailCurrentTrack]);

  // Unlock/resume AudioContext synchronously on user pointer/key gesture
  useEffect(() => {
    const handleGesture = () => {
      if (ctxRef.current) {
        if (ctxRef.current.state === 'suspended') {
          void ctxRef.current.resume().catch(() => {});
        }
      } else if (hasAudioUrl && !isVcRemoteMode) {
        ensureAudioGraph();
      }
    };
    window.addEventListener('pointerdown', handleGesture, { passive: true });
    window.addEventListener('keydown', handleGesture, { passive: true });
    return () => {
      window.removeEventListener('pointerdown', handleGesture);
      window.removeEventListener('keydown', handleGesture);
    };
  }, [ensureAudioGraph, hasAudioUrl, isVcRemoteMode]);

  // Apply real-time EQ bands, preamp, bass boost, stereo width, and spatial tone
  useEffect(() => {
    if (!ctxRef.current && hasAudioUrl && !isVcRemoteMode) {
      ensureAudioGraph();
      return;
    }
    applyEqNodes(false);
  }, [eq, spatialProfile, hasAudioUrl, isVcRemoteMode, ensureAudioGraph, applyEqNodes]);

  // Load track stream URL when track changes or recovers from error
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    setStreamError(null);

    if (!track.streamUrl || isVcRemoteMode) {
      audio.pause();
      if (audio.src) {
        audio.removeAttribute('src');
        audio.removeAttribute('data-track-id');
        audio.load();
      }
      setIsBuffering(false);
      return;
    }

    if (audio.getAttribute('data-track-id') !== track.id) {
      retriedTrackRef.current = '';
      reportedFailureRef.current = '';
      startedTrackRef.current = '';
      audio.setAttribute('data-track-id', track.id);
      audio.src = track.streamUrl;
      audio.load();
    }
  }, [track.id, track.streamUrl, isVcRemoteMode]);

  // Play / Pause control
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !track.streamUrl || isVcRemoteMode) return;

    if (isPlaying) {
      ensureAudioGraph();
      if (ctxRef.current?.state === 'suspended') {
        void ctxRef.current.resume().catch(() => {});
      }
      setIsBuffering(true);
      audio
        .play()
        .then(() => {
          setIsBuffering(false);
          applyEqNodes(false);
        })
        .catch((err: unknown) => {
          setIsBuffering(false);
          const name = err instanceof DOMException ? err.name : '';
          if (name && name !== 'NotAllowedError' && name !== 'AbortError') {
            retryOrFailCurrentTrack(audio);
          }
        });
    } else {
      audio.pause();
    }
  }, [
    isPlaying,
    track.id,
    track.streamUrl,
    isVcRemoteMode,
    ensureAudioGraph,
    applyEqNodes,
    retryOrFailCurrentTrack,
  ]);

  // Buffering stall watchdog: if a broken stream hangs silently with no data, recover automatically
  useEffect(() => {
    if (!isPlaying || !isBuffering || isVcRemoteMode || !track.streamUrl || track.id === 'idle') {
      return;
    }
    const timer = window.setTimeout(() => {
      const audio = audioRef.current;
      if (!audio) return;
      if (audio.readyState < 2 && audio.currentTime < 0.25) {
        retryOrFailCurrentTrack(audio);
      }
    }, STREAM_STALL_TIMEOUT_MS);

    return () => window.clearTimeout(timer);
  }, [isPlaying, isBuffering, isVcRemoteMode, track.id, track.streamUrl, retryOrFailCurrentTrack]);

  const seekAudio = (seconds: number) => {
    const audio = audioRef.current;
    if (audio && track.streamUrl && Number.isFinite(audio.duration)) {
      audio.currentTime = Math.max(0, Math.min(seconds, audio.duration));
      if (isPlaying && audio.paused) {
        void audio.play().catch(() => {});
      }
    }
  };

  return {
    hasAudioUrl,
    isBuffering,
    streamError,
    eqActive,
    seekAudio,
  };
}
