import { test, expect } from '@playwright/test';
import {
  channelLinkIndex,
  elementOfChannel,
  litChannelIds,
  stereoPartnerId,
} from '../../src/utils/plotSelection';

// The shared plot/list selection (issue #324): which rows light up for an item, and which item a row
// belongs to. Plot elements store channels by legacy id; everything here answers in node ids.

const ch = (id: string, n: number, extra: Record<string, unknown> = {}, legacy?: string) => ({
  id,
  kind: 'channel',
  legacy_ref: legacy ? `audio_channel_patch:${legacy}` : null,
  attributes: { list_id: 'L1', channel_number: n, ...extra },
});

const devices = [
  // a drum kit owning Kick (legacy id), Snare and OH L; OH R is only its stereo partner
  {
    id: 'kit',
    kind: 'plot_element',
    attributes: { linked_channel_ids: ['legacy-kick', 'snare', 'ohl'] },
  },
  ch('kick', 1, {}, 'legacy-kick'),
  ch('snare', 2),
  ch('ohl', 5, { stereo: true, stereo_channel: 6 }),
  ch('ohr', 6, { stereo: true, stereo_channel: 5 }),
  // a console-linked pair (partner by node id), owned by nobody
  ch('keysL', 7, { is_stereo_linked: true, stereo_partner_id: 'keysR', stereo_link_role: 'primary' }),
  ch('keysR', 8, { is_stereo_linked: true, stereo_partner_id: 'keysL', stereo_link_role: 'secondary' }),
  // a stale pointer: ch 9 still names 5 as its partner, but 5 is paired with 6
  ch('stale', 9, { stereo: true, stereo_channel: 5 }),
  // the same number in another list is not a partner
  { id: 'other6', kind: 'channel', attributes: { list_id: 'L2', channel_number: 6 } },
  // an element linked only by an edge (an import), and an element with no channels
  { id: 'vox', kind: 'plot_element', attributes: {} },
  { id: 'riser', kind: 'plot_element', attributes: {} },
  ch('voc', 3),
];
const edges = [
  { src_device_id: 'vox', dst_device_id: 'voc', signal: 'link', attributes: { role: 'channel', legacy_target: 'voc' } },
];

test('the link index maps items to channel node ids and back', () => {
  const { channelsOf, ownerOf } = channelLinkIndex(devices, edges);
  expect(channelsOf.get('kit')).toEqual(['kick', 'snare', 'ohl']);
  expect(channelsOf.get('vox')).toEqual(['voc']);
  expect(channelsOf.get('riser')).toEqual([]);
  expect(ownerOf.get('kick')).toBe('kit');
  expect(ownerOf.get('voc')).toBe('vox');
  expect(ownerOf.has('ohr')).toBe(false);
});

test('stereo partners are found in the same list by either rule', () => {
  const byId = Object.fromEntries(devices.map((d) => [d.id, d]));
  expect(stereoPartnerId(byId.ohl, devices)).toBe('ohr');
  expect(stereoPartnerId(byId.ohr, devices)).toBe('ohl');
  expect(stereoPartnerId(byId.keysL, devices)).toBe('keysR');
  expect(stereoPartnerId(byId.kick, devices)).toBeNull();
  // a partner must point back
  expect(stereoPartnerId(byId.stale, devices)).toBeNull();
});

test('an item lights its channels in order, plus stereo partners', () => {
  expect(litChannelIds({ elementId: 'kit' }, devices, edges)).toEqual(['kick', 'snare', 'ohl', 'ohr']);
  expect(litChannelIds({ elementId: 'riser' }, devices, edges)).toEqual([]);
  expect(litChannelIds({}, devices, edges)).toEqual([]);
  // a picked row with no item lights itself and its partner
  expect(litChannelIds({ channelId: 'keysR' }, devices, edges)).toEqual(['keysR', 'keysL']);
  // a channel deleted live drops out
  expect(litChannelIds({ channelId: 'gone' }, devices, edges)).toEqual([]);
});

test('a row belongs to its own item, or to the item that owns its stereo partner', () => {
  expect(elementOfChannel('snare', devices, edges)).toBe('kit');
  expect(elementOfChannel('ohr', devices, edges)).toBe('kit');
  expect(elementOfChannel('voc', devices, edges)).toBe('vox');
  expect(elementOfChannel('keysL', devices, edges)).toBeNull();
  // a stale stereo pointer does not pick the kit
  expect(elementOfChannel('stale', devices, edges)).toBeNull();
});
