import { Check, ListMusic, ListPlus, Plus, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import type { Playlist, Track } from '../types/music';
import { triggerHaptic } from '../utils/haptics';
import { validatePlaylistName } from '../utils/playerLogic';
import { LiquidButton } from './LiquidSurface';

interface PlaylistPickerModalProps {
  track: Track | null;
  playlists: Playlist[];
  onClose: () => void;
  onAddTrackToPlaylist: (playlistId: string, track: Track) => void;
  onCreatePlaylistWithTrack: (name: string, track: Track) => void;
}

export function PlaylistPickerModal({
  track,
  playlists,
  onClose,
  onAddTrackToPlaylist,
  onCreatePlaylistWithTrack,
}: PlaylistPickerModalProps) {
  const [newName, setNewName] = useState('');
  const [error, setError] = useState<string | null>(null);

  if (!track) return null;

  const handleCreateSubmit = (e: FormEvent) => {
    e.preventDefault();
    const validation = validatePlaylistName(
      newName,
      playlists.map((p) => p.name)
    );
    if (!validation.valid) {
      setError(validation.error);
      return;
    }
    triggerHaptic('selection');
    onCreatePlaylistWithTrack(validation.name, track);
    setNewName('');
    setError(null);
    onClose();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="playlist-picker-title"
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-3 sm:p-6 bg-black/65 backdrop-blur-md"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-md liquid-glass-elevated rounded-[30px] p-5 sm:p-6 space-y-4 border border-white/20 shadow-2xl max-h-[85vh] flex flex-col">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            {track.coverUrl ? (
              <img
                src={track.coverUrl}
                alt=""
                referrerPolicy="no-referrer"
                className="h-11 w-11 rounded-xl object-cover border border-white/15 shrink-0"
              />
            ) : (
              <div className="h-11 w-11 rounded-xl bg-white/10 border border-white/15 flex items-center justify-center shrink-0">
                <ListMusic className="h-5 w-5 text-sky-300" aria-hidden="true" />
              </div>
            )}
            <div className="min-w-0">
              <h2
                id="playlist-picker-title"
                className="font-display text-base sm:text-lg font-semibold text-white"
              >
                Add to Playlist
              </h2>
              <p className="text-xs text-slate-300 truncate">{track.title}</p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close Add to Playlist modal"
            className="h-9 w-9 min-h-[36px] min-w-[36px] rounded-full bg-white/10 hover:bg-white/20 flex items-center justify-center text-slate-200 cursor-pointer shrink-0"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {/* Existing playlists */}
        <div className="overflow-y-auto space-y-2 pr-0.5 max-h-56">
          {playlists.length === 0 ? (
            <p className="text-xs text-slate-400 py-3 text-center">
              No custom playlists yet — create your first one below.
            </p>
          ) : (
            playlists.map((pl) => {
              const alreadyAdded = pl.trackIds.includes(track.id);
              return (
                <button
                  key={pl.id}
                  type="button"
                  disabled={alreadyAdded}
                  onClick={() => {
                    triggerHaptic('selection');
                    onAddTrackToPlaylist(pl.id, track);
                    onClose();
                  }}
                  aria-label={
                    alreadyAdded
                      ? `${track.title} already in ${pl.name}`
                      : `Add ${track.title} to playlist ${pl.name}`
                  }
                  className={`w-full glass-row rounded-2xl px-3.5 py-2.5 flex items-center justify-between gap-3 text-left transition-colors cursor-pointer disabled:cursor-default ${
                    alreadyAdded ? 'opacity-75 bg-white/[0.06]' : 'hover:bg-white/[0.12]'
                  }`}
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-white truncate">{pl.name}</p>
                    <p className="text-[11px] text-slate-400 font-mono-tabular">
                      {pl.trackIds.length} {pl.trackIds.length === 1 ? 'track' : 'tracks'}
                    </p>
                  </div>
                  {alreadyAdded ? (
                    <span className="inline-flex items-center gap-1 text-xs text-emerald-300 font-medium shrink-0">
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Added</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs text-sky-200 font-medium shrink-0">
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Add</span>
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>

        {/* Quick Create & Add */}
        <form onSubmit={handleCreateSubmit} noValidate className="pt-3 border-t border-white/12 space-y-2">
          <label htmlFor="modal-new-playlist-name" className="block text-xs font-medium text-slate-300">
            Or create a new playlist & add this song
          </label>
          <div className="flex items-center gap-2">
            <input
              id="modal-new-playlist-name"
              type="text"
              value={newName}
              onChange={(e) => {
                setNewName(e.target.value);
                if (error) setError(null);
              }}
              placeholder="e.g. Romantic Drive"
              aria-invalid={error ? 'true' : 'false'}
              className="flex-1 h-10 px-4 rounded-full bg-black/45 border border-white/15 text-xs text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-300/80"
            />
            <LiquidButton
              type="submit"
              variant="primary"
              className="h-10 px-4 rounded-full text-xs whitespace-nowrap shrink-0"
            >
              <ListPlus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Create</span>
            </LiquidButton>
          </div>
          {error && (
            <p role="alert" className="text-xs text-rose-300">
              {error}
            </p>
          )}
        </form>
      </div>
    </div>
  );
}
