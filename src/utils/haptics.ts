/**
 * Premium Multi-Tier Haptic Feedback Engine for Ondine.
 *
 * Uses Telegram WebApp's native Taptic / HD Haptics API when available inside Telegram,
 * and falls back to carefully sculpted micro-pulse vibration envelopes on supported
 * mobile browsers via `navigator.vibrate`.
 */

export type HapticPreset =
  | 'tap'
  | 'light'
  | 'medium'
  | 'heavy'
  | 'selection'
  | 'playToggle'
  | 'skip'
  | 'like'
  | 'toggle'
  | 'scrub'
  | 'speed'
  | 'reveal'
  | 'success'
  | 'warning'
  | 'error';

export interface TelegramHapticAdapter {
  impactOccurred?: (style: 'light' | 'medium' | 'heavy' | 'soft' | 'rigid') => void;
  notificationOccurred?: (type: 'error' | 'success' | 'warning') => void;
  selectionChanged?: () => void;
}

export interface HapticEnvironment {
  tgHaptics?: TelegramHapticAdapter | null;
  vibrate?: ((pattern: number | number[]) => boolean) | null;
  reducedMotion?: boolean;
  now?: () => number;
}

interface HapticSpec {
  tgKind: 'impact' | 'notification' | 'selection';
  tgValue?: 'light' | 'medium' | 'heavy' | 'soft' | 'rigid' | 'success' | 'warning' | 'error';
  vibratePattern: number[];
  throttleMs: number;
}

export const HAPTIC_SPECS: Record<HapticPreset, HapticSpec> = {
  tap: { tgKind: 'impact', tgValue: 'light', vibratePattern: [7], throttleMs: 25 },
  light: { tgKind: 'impact', tgValue: 'light', vibratePattern: [7], throttleMs: 25 },
  medium: { tgKind: 'impact', tgValue: 'medium', vibratePattern: [12], throttleMs: 30 },
  heavy: { tgKind: 'impact', tgValue: 'heavy', vibratePattern: [18], throttleMs: 40 },
  selection: { tgKind: 'selection', vibratePattern: [5], throttleMs: 25 },
  playToggle: { tgKind: 'impact', tgValue: 'medium', vibratePattern: [11, 22, 13], throttleMs: 50 },
  skip: { tgKind: 'impact', tgValue: 'rigid', vibratePattern: [9, 18, 15], throttleMs: 45 },
  like: { tgKind: 'notification', tgValue: 'success', vibratePattern: [10, 32, 18], throttleMs: 60 },
  toggle: { tgKind: 'impact', tgValue: 'soft', vibratePattern: [8, 16, 8], throttleMs: 40 },
  scrub: { tgKind: 'selection', vibratePattern: [4], throttleMs: 55 },
  speed: { tgKind: 'impact', tgValue: 'rigid', vibratePattern: [8, 14, 10], throttleMs: 40 },
  reveal: { tgKind: 'impact', tgValue: 'soft', vibratePattern: [6], throttleMs: 110 },
  success: { tgKind: 'notification', tgValue: 'success', vibratePattern: [10, 26, 16], throttleMs: 60 },
  warning: { tgKind: 'notification', tgValue: 'warning', vibratePattern: [14, 28, 14], throttleMs: 70 },
  error: { tgKind: 'notification', tgValue: 'error', vibratePattern: [18, 34, 22], throttleMs: 80 },
};

const lastFiredAt = new Map<HapticPreset, number>();

export function resetHapticThrottle(): void {
  lastFiredAt.clear();
}

function resolveBrowserEnvironment(): HapticEnvironment {
  if (typeof window === 'undefined') {
    return { tgHaptics: null, vibrate: null, reducedMotion: false };
  }

  const reducedMotion =
    typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false;

  const tg = (
    window as unknown as {
      Telegram?: {
        WebApp?: {
          isVersionAtLeast?: (version: string) => boolean;
          HapticFeedback?: TelegramHapticAdapter;
        };
      };
    }
  ).Telegram?.WebApp;

  const tgAllowed =
    Boolean(tg?.HapticFeedback) &&
    (typeof tg?.isVersionAtLeast !== 'function' || tg.isVersionAtLeast('6.1'));

  const vibrateFn =
    typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function'
      ? (pattern: number | number[]) => navigator.vibrate(pattern)
      : null;

  return {
    tgHaptics: tgAllowed ? tg?.HapticFeedback ?? null : null,
    vibrate: vibrateFn,
    reducedMotion,
    now: () => Date.now(),
  };
}

export function triggerHaptic(
  preset: HapticPreset = 'tap',
  envOverride?: HapticEnvironment
): boolean {
  const env = envOverride ?? resolveBrowserEnvironment();
  if (env.reducedMotion) return false;

  const spec = HAPTIC_SPECS[preset] ?? HAPTIC_SPECS.tap;
  const now = env.now ? env.now() : Date.now();
  const prev = lastFiredAt.get(preset) ?? 0;
  if (spec.throttleMs > 0 && now - prev < spec.throttleMs) {
    return false;
  }
  lastFiredAt.set(preset, now);

  let fired = false;

  if (env.tgHaptics) {
    try {
      if (spec.tgKind === 'selection') {
        env.tgHaptics.selectionChanged?.();
        fired = true;
      } else if (spec.tgKind === 'notification' && spec.tgValue) {
        env.tgHaptics.notificationOccurred?.(spec.tgValue as 'error' | 'success' | 'warning');
        fired = true;
      } else if (spec.tgKind === 'impact' && spec.tgValue) {
        env.tgHaptics.impactOccurred?.(
          spec.tgValue as 'light' | 'medium' | 'heavy' | 'soft' | 'rigid'
        );
        fired = true;
      }
    } catch {
      // Fall through to Web Vibration API if Telegram bridge throws
    }
  }

  if (!fired && env.vibrate) {
    try {
      env.vibrate(spec.vibratePattern);
      fired = true;
    } catch {
      // Ignore browser permission restrictions before first gesture
    }
  }

  return fired;
}
