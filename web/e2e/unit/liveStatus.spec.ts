import { test, expect } from '@playwright/test';
import { useLiveStatus } from '../../src/composables/useLiveStatus';

test('live status reloads on a reconnect, not on the first connect', async () => {
  let reloads = 0;
  const live = useLiveStatus(() => {
    reloads += 1;
  });
  expect(live.state.value).toBe('connecting');
  live.onStatus('open'); // the page has just loaded everything itself
  expect(live.state.value).toBe('open');
  live.onStatus('closed');
  expect(live.state.value).toBe('closed');
  live.onStatus('closed'); // a refused retry
  live.onStatus('open'); // back: whatever was published meanwhile was missed
  await Promise.resolve();
  await Promise.resolve();
  expect(reloads).toBe(1);
  // a first connect that failed and then worked also catches up
  const late = useLiveStatus(() => {
    reloads += 1;
  });
  late.onStatus('closed');
  late.onStatus('open');
  await Promise.resolve();
  await Promise.resolve();
  expect(reloads).toBe(2);
  // a failing reload is not an unhandled rejection
  const failing = useLiveStatus(() => Promise.reject(new Error('offline')));
  failing.onStatus('closed');
  failing.onStatus('open');
  await new Promise((r) => setTimeout(r, 10));
});
