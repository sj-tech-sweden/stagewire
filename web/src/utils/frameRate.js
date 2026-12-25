// How smooth the 3D view's live light can be on the device it runs on (Samuel, 2026-12-25: the
// frame rate depends on the hardware). Pure, so it is unit-tested; Viewer3DDialog feeds it the
// time each drawn frame took.
//
// - `askRate`: the DMX updates a second to ask Link for. A frame that takes `ms` to draw allows
//   about 1000 / ms frames a second; more updates than that are never seen, so ask for what the
//   device draws, in steps (10, 15, 20, 30) so a jittery frame time does not re-ask all the time.
// - `nextPixelRatio`: a heavy scene (a big rig, a choir, shadows) on a phone draws fewer pixels
//   rather than fewer frames: below ~30 frames a second the ratio steps down (not under 1, or 0.75
//   on a screen that is above 2 itself), and back up towards the screen's own when there is room.

export const RATE_STEPS = [10, 15, 20, 30];
const SLOW_MS = 34; // under ~30 frames a second
const FAST_MS = 14; // over ~70: room for more pixels

export function askRate(frameMs) {
  const fps = frameMs > 0 ? 1000 / frameMs : 60;
  let rate = RATE_STEPS[0];
  for (const step of RATE_STEPS) if (fps >= step * 1.25) rate = step;
  return rate;
}

export function nextPixelRatio(current, frameMs, screen) {
  const floor = screen > 2 ? 0.75 : Math.min(1, screen);
  if (frameMs > SLOW_MS && current > floor) return Math.max(floor, Math.round((current - 0.25) * 4) / 4);
  if (frameMs < FAST_MS && current < screen) return Math.min(screen, Math.round((current + 0.25) * 4) / 4);
  return current;
}

// Still under ~25 frames a second with the fewest pixels allowed: pause the beams' shadows
export function shouldPauseShadows(ratio, frameMs, screen) {
  return frameMs > 40 && nextPixelRatio(ratio, frameMs, screen) === ratio;
}

// A rolling average of the last frame times (ms), so one slow frame does not change anything
export function frameAverage(size = 30) {
  const times = [];
  return {
    add(ms) {
      times.push(ms);
      if (times.length > size) times.shift();
    },
    get value() {
      return times.length ? times.reduce((a, b) => a + b, 0) / times.length : 0;
    },
    get full() {
      return times.length >= size;
    },
    reset() {
      times.length = 0;
    },
  };
}
