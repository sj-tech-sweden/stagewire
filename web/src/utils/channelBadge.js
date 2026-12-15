import { channelLinkIndex } from './plotSelection';

// What a plot item shows of its channels (issue #325): a badge and an optional list under it.
// Mirrors api/app/domains/graph/channel_badge.py (the printed plot report); keep the two in step,
// both are pinned by tests (e2e/unit/channelBadge.spec.ts, api tests/test_channel_badge.py).
//
// - The badge is the item's channel numbers, as ranges where they run on ("1–5") and a list where
//   they do not ("1, 4, 9"), then the name of its main (first) channel: "1–5 Kick". A long scatter
//   is cut after MAX_PARTS parts with an ellipsis, so a badge stays one short line.
// - The list under the item is one "<number> <name>" line per channel, in the item's own order.
//   The item's `channel_list` attribute: true / false when set in the inspector, absent for the
//   default, which shows it for an item with two or more channels.

export const MAX_PARTS = 4;
const DASH = '–';

export function numberRanges(numbers) {
  const nums = [...new Set(numbers.filter((n) => n != null).map(Number))].sort((a, b) => a - b);
  const parts = [];
  for (let i = 0; i < nums.length; ) {
    let j = i;
    while (j + 1 < nums.length && nums[j + 1] === nums[j] + 1) j += 1;
    parts.push(i === j ? String(nums[i]) : `${nums[i]}${DASH}${nums[j]}`);
    i = j + 1;
  }
  return (parts.length > MAX_PARTS ? [...parts.slice(0, MAX_PARTS - 1), '…'] : parts).join(', ');
}

// channels: [{ number, name }] in the item's order
export function badgeText(channels) {
  if (!channels.length) return '';
  return `${numberRanges(channels.map((c) => c.number))} ${(channels[0].name || '').trim()}`.trim();
}

export function showsList(setting, count) {
  return typeof setting === 'boolean' ? setting : count >= 2;
}

export function listLines(channels) {
  return channels.map((c) => `${c.number ?? ''} ${c.name || ''}`.trim());
}

// Every plot element's channels as the plot shows them, by element node id:
// { channels: [{ id, number, name }], badge, lines (empty when the list is off) }. Elements with
// no channels are left out. Derived from the graph, so it follows co-editors live.
export function elementChannelInfo(devices, edges) {
  const { channelsOf } = channelLinkIndex(devices, edges);
  const byId = new Map(devices.map((d) => [d.id, d]));
  const out = new Map();
  for (const [elementId, ids] of channelsOf) {
    const channels = ids
      .map((id) => byId.get(id))
      .filter(Boolean)
      .map((c) => ({ id: c.id, number: c.attributes?.channel_number ?? null, name: c.name || c.attributes?.source_label || '' }));
    if (!channels.length) continue;
    const setting = byId.get(elementId)?.attributes?.channel_list;
    out.set(elementId, {
      channels,
      badge: badgeText(channels),
      lines: showsList(setting, channels.length) ? listLines(channels) : [],
    });
  }
  return out;
}
