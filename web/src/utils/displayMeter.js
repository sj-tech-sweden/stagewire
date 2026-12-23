// Meter maths for the display screens (issue #341), kept out of the component so it can be unit
// tested. Link sends whole dB on Mixing Station's meter scale: silence is sent as the floor (-60),
// and Allen & Heath desks (GLD, CQ) put full scale at +18 (`dbfsOffset` in /console/information).
// The tap is Mixing Station's channel meter, pre-fader and pre-mute (checked on a GLD-80, issue
// #338), so it shows signal arriving even with the fader down or the channel muted. It can differ
// from a CQ's own post-fader meters.

export const METER_FLOOR_DB = -60;
export const METER_FULL_SCALE_DB = 18;
export const METER_STEP_DB = 6;
// 13 segments of 6 dB: -60 .. +18.
export const METER_SEGMENTS = (METER_FULL_SCALE_DB - METER_FLOOR_DB) / METER_STEP_DB;
// How long the peak marker stays before it drops to a newer, lower peak.
export const PEAK_HOLD_MS = 1500;
// Link repeats a steady level every second; a reading older than this is a lost feed.
export const LEVELS_STALE_MS = 2500;

// The segment (0-based, from the bottom) that a dB value lights up to; -1 for silence.
export function segmentFor(db) {
  if (db == null || db <= METER_FLOOR_DB) return -1;
  const index = Math.ceil((db - METER_FLOOR_DB) / METER_STEP_DB) - 1;
  return Math.min(index, METER_SEGMENTS - 1);
}

// Green up to 0 (nominal), amber up to +12, red for the top 6 dB below full scale.
export function segmentZone(index) {
  const top = METER_FLOOR_DB + (index + 1) * METER_STEP_DB;
  if (top > 12) return 'red';
  if (top > 0) return 'amber';
  return 'green';
}

// The peak marker after a new peak reading at `nowMs`. A louder peak replaces the held one at once;
// a quieter one only once the hold has run out, so a short transient stays visible.
export function holdPeak(held, peak, nowMs) {
  if (peak == null) {
    return held && nowMs - held.at <= PEAK_HOLD_MS ? held : null;
  }
  if (!held || peak >= held.db || nowMs - held.at > PEAK_HOLD_MS) return { db: peak, at: nowMs };
  return held;
}

// One channel's reading from the `mixer_levels` section: `{ level, peak, stale }`. Stale (no
// section, an old section, or no fresh reading for the channel) is drawn grey, never as silence.
export function levelFor(section, number, nowMs) {
  const channel = section?.channels?.find((c) => c.number === number);
  // `arrived_at` is stamped by the screen on arrival (its own clock); `received_at` is the server's.
  const at = section?.arrived_at ?? section?.received_at;
  const fresh = at != null && nowMs - at <= LEVELS_STALE_MS;
  if (!channel || !fresh || channel.level == null) return { level: null, peak: null, stale: true };
  return { level: channel.level, peak: channel.peak ?? channel.level, stale: false };
}
