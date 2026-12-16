// Workspace helpers: stereo pair tiles (the console's Stereo links tab).
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { stripStereoSuffix } from './consolePlans';
import { parseNumberRanges } from './stripPicker';

// --- stereo pair tiles (the console's Stereo links tab) --------------------------------------
// One tile per channel pair the console can link: 1-2, 3-4, ... for 'odd_even' pairing (how GLD / SQ /
// CL pair strips); 'adjacent' also allows N / N+1 but still tiles the aligned pairs (any other
// linked pair is shown as a tile too, so nothing linked is hidden). The range stops at the
// console's mono inputs (profile.dsp_inputs.mono, else mixer_inputs, else the highest channel
// number). A channel that does not exist yet is `missing`: linking creates it, like the Inputs
// page's Stereo toggle. State: 'linked' (the two are a pair), 'free', or 'blocked' (a leg is linked
// to a different channel; unlink that first).
// channels: [{id, channel_number, source_label, is_stereo_linked, stereo_link_role, stereo_partner_id}]
export function stereoPairTiles(channels, profile = null, mixerInputs = null) {
  const byNumber = new Map((channels || []).map((c) => [Number(c.channel_number), c]));
  const top = Math.max(0, ...byNumber.keys());
  const mono = Number(profile?.dsp_inputs?.mono) || 0;
  const limit = mono || Number(mixerInputs) || top;
  const tiles = new Map();
  const add = (low) => {
    const high = low + 1;
    if (tiles.has(low) || high > Math.max(limit, top)) return;
    const a = byNumber.get(low) || null;
    const b = byNumber.get(high) || null;
    const together = !!(a?.is_stereo_linked && b?.is_stereo_linked && (a.stereo_partner_id === b.id || b.stereo_partner_id === a.id));
    const elsewhere = [a, b].some((c) => c?.is_stereo_linked && !together);
    const names = [pairLegName(a), pairLegName(b)];
    tiles.set(low, {
      low,
      high,
      label: `${low}–${high}`,
      state: together ? 'linked' : elsewhere ? 'blocked' : 'free',
      a,
      b,
      missing: [a ? null : low, b ? null : high].filter((n) => n != null),
      outOfRange: high > limit,
      // what the tile shows under the numbers: "Drums L/R" for a pair sharing a base name,
      // "Kick · Snare" for two different channels; empty when neither exists yet
      names,
      caption: pairCaption(names[0], names[1]),
      // full text for the tooltip: "Ch 1 Drums L · Ch 2 Drums R" (a missing leg reads "Ch 2 +")
      captionTitle: [
        [low, names[0], a],
        [high, names[1], b],
      ]
        .map(([n, name, c]) => `Ch ${n} ${c ? name : '+'}`.trim())
        .join(' · '),
    });
  };
  for (let low = 1; low + 1 <= Math.max(limit, 0); low += 2) add(low);
  // linked pairs that are not on the aligned grid (adjacent pairing, e.g. 2-3) still get a tile
  for (const c of channels || []) {
    if (c.is_stereo_linked && c.stereo_link_role === 'primary') add(Number(c.channel_number));
  }
  return [...tiles.values()].sort((x, y) => x.low - y.low);
}

const pairLegName = (c) => String(c?.source_label || c?.name || '').trim();

// The line under a pair tile's numbers. Both legs with the same base name ("Drums L" + "Drums R")
// read "Drums L/R"; otherwise the names are joined ("Kick · Snare"); a missing leg adds nothing.
export function pairCaption(nameA, nameB) {
  const a = String(nameA || '').trim();
  const b = String(nameB || '').trim();
  const baseA = stripStereoSuffix(a);
  const baseB = stripStereoSuffix(b);
  if (a && b && baseA && baseA === baseB) return `${baseA} L/R`;
  return [a, b].filter(Boolean).join(' · ');
}

// The tiles a "1-16" range covers: both legs inside the range (so "1-15" leaves 15–16 alone).
export function tilesInRange(tiles, text) {
  const wanted = new Set(parseNumberRanges(text));
  return (tiles || []).filter((t) => wanted.has(t.low) && wanted.has(t.high));
}
