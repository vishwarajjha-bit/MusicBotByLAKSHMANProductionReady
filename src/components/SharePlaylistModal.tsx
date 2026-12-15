import { Check, Copy, Link2, ListMusic, Loader2, Play, Radio, Send, Share2, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { IncomingSharedPlaylist, PlaylistShareKind, SharedPlaylistModalState } from '../types/music';
import { formatDuration } from '../utils/playerLogic';
import { openTelegramShareLink } from '../utils/telegramBridge';
import { LiquidButton } from './LiquidSurface';

function kindLabel(kind: PlaylistShareKind): string {
  if (kind === 'user_recents') return 'My Recents · Max 10';
  if (kind === 'group_user_recents') return 'My Group Requests · Max 10';
  if (kind === 'group_recents') return 'Group Recents · Max 15';
  return 'Personal Cloud Playlist';
}

interface SharePlaylistModalProps {
  state: SharedPlaylistModalState | null;
  isTelegramEnv: boolean;
  onClose: () => void;
}

export function SharePlaylistModal({ state, isTelegramEnv, onClose }: SharePlaylistModalProps) {
  const [copiedField, setCopiedField] = useState<'link' | 'cmd' | null>(null);

  useEffect(() => {
    setCopiedField(null);
  }, [state?.telegramLink, state?.playCommand]);

  useEffect(() => {
    if (!state) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [state, onClose]);

  if (!state) return null;

  const copyText = async (text: string, field: 'link' | 'cmd') => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedField(field);
      window.setTimeout(() => setCopiedField((prev) => (prev === field ? null : prev)), 2200);
    } catch {
      // Clipboard blocked in restricted sandbox; text remains selectable in input
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="share-playlist-title"
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-3 sm:p-6 bg-black/75 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg liquid-glass rounded-[32px] p-5 sm:p-6 border border-white/15 space-y-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-mono-tabular text-sky-300 uppercase tracking-wider">
              {kindLabel(state.kind)}
            </p>
            <h2
              id="share-playlist-title"
              className="font-display text-xl font-semibold text-white truncate mt-0.5"
            >
              Share “{state.name}”
            </h2>
            {!state.loading && !state.error && (
              <p className="text-xs text-slate-400 mt-1">
                {state.trackCount} {state.trackCount === 1 ? 'song' : 'songs'} ready to queue in any
                Telegram group
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close share dialog"
            className="h-10 w-10 rounded-full hover:bg-white/15 flex items-center justify-center text-slate-300 hover:text-white cursor-pointer shrink-0"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        {state.loading ? (
          <div className="py-10 flex flex-col items-center justify-center gap-3 text-slate-300">
            <Loader2 className="h-6 w-6 animate-spin text-sky-300" aria-hidden="true" />
            <p className="text-sm">Generating shareable playlist link…</p>
          </div>
        ) : state.error ? (
          <div className="rounded-2xl bg-rose-500/15 border border-rose-400/30 p-4 text-sm text-rose-200">
            {state.error}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="space-y-1.5">
              <label
                htmlFor="share-play-command"
                className="text-xs font-medium text-sky-200 flex items-center gap-1.5"
              >
                <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Paste in any group chat to queue full playlist</span>
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="share-play-command"
                  type="text"
                  readOnly
                  value={state.playCommand}
                  onFocus={(e) => e.currentTarget.select()}
                  className="flex-1 h-11 px-4 rounded-2xl bg-black/45 border border-white/15 text-xs font-mono-tabular text-white focus:outline-none focus:ring-2 focus:ring-sky-300/80"
                />
                <LiquidButton
                  type="button"
                  variant="primary"
                  onClick={() => void copyText(state.playCommand, 'cmd')}
                  aria-label="Copy /play command"
                  className="h-11 px-4 rounded-2xl text-xs font-medium whitespace-nowrap shrink-0"
                >
                  {copiedField === 'cmd' ? (
                    <>
                      <Check className="h-4 w-4" aria-hidden="true" />
                      <span>Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-4 w-4" aria-hidden="true" />
                      <span>Copy /play</span>
                    </>
                  )}
                </LiquidButton>
              </div>
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="share-playlist-link"
                className="text-xs font-medium text-slate-300 flex items-center gap-1.5"
              >
                <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Playlist Share Link</span>
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="share-playlist-link"
                  type="text"
                  readOnly
                  value={state.telegramLink}
                  onFocus={(e) => e.currentTarget.select()}
                  className="flex-1 h-11 px-4 rounded-2xl bg-black/45 border border-white/15 text-xs font-mono-tabular text-slate-200 focus:outline-none focus:ring-2 focus:ring-sky-300/80"
                />
                <LiquidButton
                  type="button"
                  variant="subtle"
                  onClick={() => void copyText(state.telegramLink, 'link')}
                  aria-label="Copy playlist link"
                  className="h-11 px-4 rounded-2xl text-xs font-medium whitespace-nowrap shrink-0"
                >
                  {copiedField === 'link' ? (
                    <>
                      <Check className="h-4 w-4 text-emerald-300" aria-hidden="true" />
                      <span>Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-4 w-4" aria-hidden="true" />
                      <span>Copy Link</span>
                    </>
                  )}
                </LiquidButton>
              </div>
            </div>

            <div className="pt-2 border-t border-white/10 flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-slate-400">
                Anyone can listen natively in Personal Mode. Group Admins can queue to VC via{' '}
                <code className="text-slate-200">/play &lt;link&gt;</code>.
              </p>
              {isTelegramEnv && (
                <LiquidButton
                  type="button"
                  variant="elevated"
                  onClick={() => {
                    openTelegramShareLink(
                      state.telegramLink,
                      `🎵 ${state.name} (${state.trackCount} songs) — Play in group:\n${state.playCommand}`
                    );
                  }}
                  className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap shrink-0"
                >
                  <Send className="h-3.5 w-3.5 text-sky-300" aria-hidden="true" />
                  <span>Share in Telegram</span>
                </LiquidButton>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

interface IncomingSharedPlaylistModalProps {
  shared: IncomingSharedPlaylist | null;
  canQueueToVc: boolean;
  onClose: () => void;
  onPlayPersonal: (shared: IncomingSharedPlaylist) => void;
  onQueueToVc: (shared: IncomingSharedPlaylist) => void;
}

export function IncomingSharedPlaylistModal({
  shared,
  canQueueToVc,
  onClose,
  onPlayPersonal,
  onQueueToVc,
}: IncomingSharedPlaylistModalProps) {
  if (!shared) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="incoming-shared-title"
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-3 sm:p-6 bg-black/75 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg liquid-glass rounded-[32px] p-5 sm:p-6 border border-white/15 space-y-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-mono-tabular text-sky-300 uppercase tracking-wider flex items-center gap-1.5">
              <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Shared Playlist · {shared.ownerName}</span>
            </p>
            <h2
              id="incoming-shared-title"
              className="font-display text-xl font-semibold text-white truncate mt-0.5"
            >
              {shared.name}
            </h2>
            <p className="text-xs text-slate-400 mt-0.5 font-mono-tabular">
              {shared.tracks.length} {shared.tracks.length === 1 ? 'track' : 'tracks'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close shared playlist preview"
            className="h-10 w-10 rounded-full hover:bg-white/15 flex items-center justify-center text-slate-300 hover:text-white cursor-pointer shrink-0"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <ul className="space-y-1.5 max-h-60 overflow-y-auto pr-1 border-y border-white/10 py-3">
          {shared.tracks.map((track, idx) => (
            <li
              key={`${track.id}-${idx}`}
              className="glass-row rounded-xl px-3 py-2 flex items-center justify-between gap-3 text-xs"
            >
              <div className="min-w-0 flex-1">
                <p className="text-white font-medium truncate">
                  {idx + 1}. {track.title}
                </p>
                <p className="text-slate-400 truncate">{track.artist}</p>
              </div>
              <span className="font-mono-tabular text-slate-400 shrink-0">
                {formatDuration(track.duration)}
              </span>
            </li>
          ))}
        </ul>

        <div className="flex flex-wrap items-center justify-end gap-2">
          <LiquidButton
            type="button"
            variant="subtle"
            onClick={() => onPlayPersonal(shared)}
            className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Play Here</span>
          </LiquidButton>
          {canQueueToVc && (
            <LiquidButton
              type="button"
              variant="primary"
              onClick={() => onQueueToVc(shared)}
              className="h-10 px-4 rounded-full text-xs font-medium whitespace-nowrap"
            >
              <ListMusic className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Queue All to Group VC</span>
            </LiquidButton>
          )}
        </div>
      </div>
    </div>
  );
}
