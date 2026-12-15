import assert from 'node:assert/strict';
import test from 'node:test';
import { resetHapticThrottle, triggerHaptic } from './haptics';

test('triggerHaptic dispatches native Telegram impact, selection, and notification presets', () => {
  resetHapticThrottle();
  const calls: string[] = [];
  const env = {
    tgHaptics: {
      impactOccurred: (style: string) => calls.push(`impact:${style}`),
      notificationOccurred: (type: string) => calls.push(`notify:${type}`),
      selectionChanged: () => calls.push('selection'),
    },
    vibrate: () => {
      calls.push('vibrate');
      return true;
    },
    now: () => 1000,
  };

  assert.equal(triggerHaptic('playToggle', env), true);
  assert.equal(triggerHaptic('selection', env), true);
  assert.equal(triggerHaptic('like', env), true);
  assert.equal(triggerHaptic('speed', env), true);
  assert.deepEqual(calls, ['impact:medium', 'selection', 'notify:success', 'impact:rigid']);
});

test('triggerHaptic falls back to sculpted navigator.vibrate patterns outside Telegram', () => {
  resetHapticThrottle();
  const patterns: Array<number | number[]> = [];
  const env = {
    tgHaptics: null,
    vibrate: (pattern: number | number[]) => {
      patterns.push(pattern);
      return true;
    },
    now: () => 2000,
  };

  assert.equal(triggerHaptic('skip', env), true);
  assert.equal(triggerHaptic('error', env), true);
  assert.deepEqual(patterns, [
    [9, 18, 15],
    [18, 34, 22],
  ]);
});

test('triggerHaptic respects throttling and reduced-motion preferences', () => {
  resetHapticThrottle();
  let t = 5000;
  let count = 0;
  const env = {
    tgHaptics: null,
    vibrate: () => {
      count += 1;
      return true;
    },
    now: () => t,
  };

  assert.equal(triggerHaptic('reveal', env), true);
  t += 30;
  assert.equal(triggerHaptic('reveal', env), false);
  t += 120;
  assert.equal(triggerHaptic('reveal', env), true);
  assert.equal(count, 2);

  // Reduced motion disables vibration cleanly
  assert.equal(triggerHaptic('playToggle', { ...env, reducedMotion: true, now: () => 9000 }), false);
});
