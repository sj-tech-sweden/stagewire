// DMX recordings for the 3D view, as api/app/domains/lighting/recordings.py stores them: frames
// [t_ms, universe, data], where data is all 512 levels for a universe's first frame and
// [[channel (1-based), value], ...] changes after that. Pure, so it is unit tested.

// The frames to save from a list of samples [t, { universe: levels }] (pure, unit tested).
export function encodeSamples(samples) {
  const out = [];
  const last = {};
  for (const [t, byUniverse] of samples) {
    for (const [key, levels] of Object.entries(byUniverse)) {
      const u = Number(key);
      if (!last[u]) {
        out.push([t, u, [...levels]]);
      } else {
        const changes = [];
        levels.forEach((v, i) => v !== last[u][i] && changes.push([i + 1, v]));
        if (changes.length) out.push([t, u, changes]);
      }
      last[u] = [...levels];
    }
  }
  return out;
}

// A player over saved frames: at(t) gives { universe: levels } at t ms (pure, unit tested).
export function createPlayer(frames) {
  let index = 0;
  let state = {};
  let lastT = -1;
  const duration = frames.length ? frames[frames.length - 1][0] : 0;
  function at(t) {
    if (t < lastT) {
      index = 0;
      state = {};
    }
    lastT = t;
    while (index < frames.length && frames[index][0] <= t) {
      const [, u, data] = frames[index];
      if (data.length && typeof data[0] === 'number') state[u] = [...data];
      else {
        const levels = state[u] || (state[u] = new Array(512).fill(0));
        for (const [ch, v] of data) levels[ch - 1] = v;
      }
      index += 1;
    }
    return state;
  }
  return { at, duration };
}
