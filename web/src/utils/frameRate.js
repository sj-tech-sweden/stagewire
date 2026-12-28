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
// - the detail levels below: what to leave out when fewer pixels are not enough, and what to add
//   on a machine with room to spare.

export const RATE_STEPS = [10, 15, 20, 30];
const SLOW_MS = 34; // under ~30 frames a second
const FAST_MS = 14; // over ~70: room for more pixels

export function askRate(frameMs) {
  const fps = frameMs > 0 ? 1000 / frameMs : 60;
  let rate = RATE_STEPS[0];
  for (const step of RATE_STEPS) if (fps >= step * 1.25) rate = step;
  return rate;
}

// `cap` is the most pixels the detail level allows (maxPixelRatio), the screen's own at most
export function nextPixelRatio(current, frameMs, screen, cap = screen) {
  const floor = screen > 2 ? 0.75 : Math.min(1, screen);
  const top = Math.max(floor, Math.min(screen, cap));
  if (current > top) return top;
  if (frameMs > SLOW_MS && current > floor) return Math.max(floor, Math.round((current - 0.25) * 4) / 4);
  if (frameMs < FAST_MS && current < top) return Math.min(top, Math.round((current + 0.25) * 4) / 4);
  return current;
}

// --- detail levels (Samuel, 2026-12-25: more detail on a powerful machine, less with a big rig on
// a small one). What each level draws is in DETAIL; the view starts at `startDetail` (a guess from
// the device and the size of the rig), then `nextDetail` moves it while it runs: down when frames
// are still slow with the fewest pixels, up when there is plenty of room. It goes up only until it
// has once had to go down, so it settles instead of swinging between two levels.
export const DETAILS = ['low', 'medium', 'high'];
export const DETAIL = {
  // shadowMap: each shadow-casting light's map (0 = no shadows); casters: how many of the brightest
  // beams cast them; lights: real lights on the brightest beams (the rest glow but light nothing);
  // people: 'full', or 'simple' (no faces, fingers or other small parts); singers likewise;
  // surfaces: 'full', or 'simple' (the models' textures and reflections left out)
  high: { shadowMap: 1024, casters: 8, lights: 8, people: 'full', singers: 'full', surfaces: 'full', pixels: Infinity },
  medium: { shadowMap: 512, casters: 4, lights: 8, people: 'full', singers: 'simple', surfaces: 'full', pixels: 2 },
  low: { shadowMap: 0, casters: 0, lights: 4, people: 'simple', singers: 'simple', surfaces: 'simple', pixels: 1.5 },
};

export const maxPixelRatio = (detail, screen) => Math.min(screen, DETAIL[detail]?.pixels ?? screen);

// A software renderer (no GPU) is the slowest there is; a phone or a small machine (few cores,
// little memory) starts in the middle; a big rig or a big choir starts a level lower again.
const SOFTWARE_GPU = /swiftshader|llvmpipe|softpipe|software|basic render/i;
export function startDetail({ gpu = '', cores = 8, memoryGb = 8, phone = false, fixtures = 0, people = 0 } = {}) {
  let level = 2;
  if (SOFTWARE_GPU.test(gpu)) level = 0;
  else if (phone || cores <= 4 || memoryGb <= 4) level = 1;
  const load = fixtures + people / 2;
  if (load > 150) level -= 2;
  else if (load > 60) level -= 1;
  return DETAILS[Math.max(0, level)];
}

// The level to draw at next: one lower when frames come over 40 ms apart (under ~25 a second)
// with the fewest pixels, one higher when they come under 12 ms apart with every pixel the level
// allows and the view has not had to go down yet.
export function nextDetail(detail, { ratio, frameMs, screen, wentDown = false }) {
  const i = Math.max(0, DETAILS.indexOf(detail));
  if (frameMs > 40 && i > 0 && nextPixelRatio(ratio, frameMs, screen, maxPixelRatio(detail, screen)) === ratio) {
    return DETAILS[i - 1];
  }
  if (frameMs < 12 && !wentDown && i < DETAILS.length - 1 && ratio >= maxPixelRatio(detail, screen)) return DETAILS[i + 1];
  return detail;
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
