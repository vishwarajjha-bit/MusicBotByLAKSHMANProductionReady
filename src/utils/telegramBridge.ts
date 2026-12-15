import type { TelegramContextInfo, Track } from '../types/music';
import { triggerHaptic } from './haptics';

interface TelegramWebAppLike {
  ready?: () => void;
  expand?: () => void;
  platform?: string;
  colorScheme?: 'dark' | 'light';
  initData?: string;
  initDataUnsafe?: {
    start_param?: string;
    user?: {
      id?: number;
      first_name?: string;
      username?: string;
    };
  };
  HapticFeedback?: {
    impactOccurred?: (style: 'light' | 'medium' | 'heavy' | 'soft' | 'rigid') => void;
    selectionChanged?: () => void;
  };
  isVersionAtLeast?: (version: string) => boolean;
  requestWriteAccess?: (callback?: (granted: boolean) => void) => void;
  openTelegramLink?: (url: string) => void;
  sendData?: (data: string) => void;
}

function getTg(): TelegramWebAppLike | null {
  if (typeof window === 'undefined') return null;
  const tg = (window as unknown as { Telegram?: { WebApp?: TelegramWebAppLike } }).Telegram?.WebApp;
  return tg ?? null;
}

export function getTelegramInitData(): string {
  const tg = getTg();
  const sdkData = tg?.initData?.trim();
  if (sdkData) return sdkData;

  if (typeof window !== 'undefined') {
    const hash = window.location.hash.replace(/^#/, '');
    if (hash) {
      const hashParams = new URLSearchParams(hash);
      const fromHash = hashParams.get('tgWebAppData')?.trim();
      if (fromHash) return fromHash;
    }
    const search = new URLSearchParams(window.location.search);
    const fromSearch = search.get('tgWebAppData')?.trim();
    if (fromSearch) return fromSearch;
  }
  return '';
}

function parseUserFromInitData(rawInitData: string): { id?: number; first_name?: string; username?: string } | null {
  if (!rawInitData) return null;
  try {
    const params = new URLSearchParams(rawInitData);
    const userRaw = params.get('user');
    if (!userRaw) return null;
    return JSON.parse(userRaw) as { id?: number; first_name?: string; username?: string };
  } catch {
    return null;
  }
}

export function extractStartParam(): string {
  const tg = getTg();
  const unsafeParam = tg?.initDataUnsafe?.start_param?.trim();
  if (unsafeParam) return unsafeParam;

  const rawInitData = getTelegramInitData();
  if (rawInitData) {
    const initParams = new URLSearchParams(rawInitData);
    const initStart = initParams.get('start_param')?.trim();
    if (initStart) return initStart;
  }

  if (typeof window !== 'undefined') {
    const search = new URLSearchParams(window.location.search);
    const plParam = search.get('pl')?.trim();
    if (plParam) {
      return plParam.startsWith('pl_') ? plParam : `pl_${plParam}`;
    }
    const vcParam = search.get('vc') || search.get('tgWebAppStartParam');
    if (vcParam) {
      if (vcParam.startsWith('vc_') || vcParam.startsWith('vcsearch_') || vcParam.startsWith('pl_')) {
        return vcParam;
      }
      return `vc_${vcParam}`;
    }
    const hash = window.location.hash.replace(/^#/, '');
    if (hash) {
      const hashParams = new URLSearchParams(hash);
      const hp = hashParams.get('tgWebAppStartParam');
      if (hp) return hp;
    }
  }
  return '';
}

export function parseVcChatIdFromStartParam(startParam: string): string | null {
  const match = /^(?:vc|vcsearch)_(-?\d{3,22})$/.exec(startParam.trim());
  return match ? match[1] : null;
}

export function isVcSearchStartParam(startParam: string): boolean {
  return /^vcsearch_(-?\d{3,22})$/.test(startParam.trim());
}

export function parseSharedPlaylistFromStartParam(startParam: string): string | null {
  const match = /^pl_([A-Za-z0-9_-]{6,24})$/.exec(startParam.trim());
  return match ? match[1] : null;
}

export function initTelegramMiniApp(): TelegramContextInfo {
  const tg = getTg();
  const startParam = extractStartParam();
  const rawInitData = getTelegramInitData();
  if (tg || rawInitData) {
    try {
      tg?.ready?.();
      tg?.expand?.();
    } catch {
      // Safe fallback outside Telegram container
    }
    const user = tg?.initDataUnsafe?.user || parseUserFromInitData(rawInitData);
    return {
      isTelegramEnv: true,
      platform: tg?.platform || 'telegram',
      userId: typeof user?.id === 'number' && user.id > 0 ? user.id : undefined,
      userName: user?.first_name || user?.username || 'Telegram Listener',
      colorScheme: tg?.colorScheme === 'light' ? 'light' : 'dark',
      initDataReady: Boolean(rawInitData),
      rawInitData,
      startParam,
    };
  }

  return {
    isTelegramEnv: false,
    platform: 'Web Preview',
    userId: undefined,
    userName: 'Guest Session',
    colorScheme: 'dark',
    initDataReady: false,
    rawInitData: '',
    startParam,
  };
}

export function triggerTelegramHaptic(style: 'light' | 'medium' | 'selection' = 'light'): void {
  const tg = getTg() as
    | (ReturnType<typeof getTg> & {
        isVersionAtLeast?: (version: string) => boolean;
      })
    | undefined;
  if (!tg?.HapticFeedback) return;
  if (typeof tg.isVersionAtLeast === 'function' && !tg.isVersionAtLeast('6.1')) {
    return;
  }
  try {
    if (style === 'selection') {
      tg.HapticFeedback.selectionChanged?.();
    } else {
      tg.HapticFeedback.impactOccurred?.(style);
    }
  } catch {
    // Ignore when running outside Telegram client
  }
}

export function buildBotSyncPayload(track: Track, isPlaying: boolean, progress: number) {
  return {
    event: 'ondine_player_sync',
    trackId: track.id,
    vidid: track.vidid || track.id,
    title: track.title,
    artist: track.artist,
    isPlaying,
    positionSec: Math.floor(progress),
    durationSec: track.duration,
  };
}

export function sendPayloadToTelegramBot(payload: object): boolean {
  const tg = getTg();
  if (tg?.sendData) {
    try {
      tg.sendData(JSON.stringify(payload));
      return true;
    } catch {
      return false;
    }
  }
  return false;
}

/**
 * Triggers Telegram's official native Bot DM Terms & Conditions consent popup
 * (`WebApp.requestWriteAccess`) so the bot can safely DM lyrics & alerts without spam reports.
 */
export function requestTelegramWriteAccess(): Promise<{
  supported: boolean;
  granted: boolean;
}> {
  const tg = getTg();
  if (!tg || typeof tg.requestWriteAccess !== 'function') {
    return Promise.resolve({ supported: false, granted: false });
  }
  if (typeof tg.isVersionAtLeast === 'function' && !tg.isVersionAtLeast('6.9')) {
    return Promise.resolve({ supported: false, granted: false });
  }
  return new Promise((resolve) => {
    let settled = false;
    const timeout = window.setTimeout(() => {
      if (!settled) {
        settled = true;
        resolve({ supported: true, granted: false });
      }
    }, 15_000);
    try {
      tg.requestWriteAccess?.((granted: boolean) => {
        if (!settled) {
          settled = true;
          window.clearTimeout(timeout);
          resolve({ supported: true, granted: Boolean(granted) });
        }
      });
    } catch {
      if (!settled) {
        settled = true;
        window.clearTimeout(timeout);
        resolve({ supported: false, granted: false });
      }
    }
  });
}

export function openTelegramShareLink(url: string, text: string): boolean {
  const tg = getTg();
  const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
  if (tg?.openTelegramLink) {
    try {
      tg.openTelegramLink(shareUrl);
      return true;
    } catch {
      return false;
    }
  }
  return false;
}

const GUEST_OWNER_STORAGE_KEY = 'ondine_guest_owner_id';

export function getOrCreateGuestOwnerId(): string {
  if (typeof window === 'undefined') return 'preview-listener';
  try {
    const existing = window.localStorage.getItem(GUEST_OWNER_STORAGE_KEY);
    if (existing && /^[A-Za-z0-9_-]{6,48}$/.test(existing)) {
      return existing;
    }
    const created = `web_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
    window.localStorage.setItem(GUEST_OWNER_STORAGE_KEY, created);
    return created;
  } catch {
    return 'preview-listener';
  }
}
