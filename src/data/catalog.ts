import type { Playlist, Track, TrackPalette } from '../types/music';

export const DEFAULT_PALETTES: TrackPalette[] = [
  {
    primary: '#7dd3fc',
    secondary: '#1e3a8a',
    rippleRgb: '147, 213, 255',
  },
  {
    primary: '#5eead4',
    secondary: '#134e4a',
    rippleRgb: '134, 239, 222',
  },
  {
    primary: '#fcd34d',
    secondary: '#78350f',
    rippleRgb: '253, 214, 128',
  },
  {
    primary: '#93c5fd',
    secondary: '#172554',
    rippleRgb: '165, 206, 255',
  },
];

export const DEFAULT_WAVEFORM: number[] = [
  0.34, 0.52, 0.71, 0.64, 0.45, 0.82, 0.94, 0.78, 0.56, 0.42, 0.68, 0.89,
  0.74, 0.58, 0.39, 0.61, 0.85, 0.96, 0.79, 0.63, 0.48, 0.72, 0.84, 0.67,
  0.51, 0.36, 0.59, 0.77, 0.88, 0.69, 0.54, 0.43, 0.62, 0.51, 0.38, 0.28,
];

const IDLE_COVER_SVG = `data:image/svg+xml;utf8,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
    <defs>
      <radialGradient id="g" cx="32%" cy="28%" r="78%">
        <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.55"/>
        <stop offset="55%" stop-color="#0f172a"/>
        <stop offset="100%" stop-color="#05070c"/>
      </radialGradient>
    </defs>
    <rect width="512" height="512" fill="url(#g)"/>
    <circle cx="256" cy="256" r="136" fill="none" stroke="rgba(255,255,255,0.16)" stroke-width="2"/>
    <circle cx="256" cy="256" r="82" fill="none" stroke="rgba(125,211,252,0.28)" stroke-width="2"/>
    <path d="M238 206v94.5a26 26 0 1 1-16-24V222l76-18v78.5a26 26 0 1 1-16-24V186l-44 20z" fill="rgba(255,255,255,0.72)"/>
  </svg>`
)}`;

export const IDLE_TRACK: Track = {
  id: 'idle',
  title: 'Select any song to stream',
  artist: 'Ondine Music',
  album: 'Search or browse Home',
  duration: 0,
  mood: 'Deep Focus',
  coverUrl: IDLE_COVER_SVG,
  bpm: 96,
  formatLabel: 'Hi-Res Stream',
  palette: DEFAULT_PALETTES[0],
  waveform: DEFAULT_WAVEFORM,
  lyrics: [{ time: 0, text: 'Pick any song from Home or paste a YouTube link to begin.' }],
};

export const INITIAL_PLAYLISTS: Playlist[] = [];
