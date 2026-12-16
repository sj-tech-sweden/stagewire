// Workspace helpers: soft patch by port, its targets, split sources and the tile grid.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { endpointLabel, endpointShortages, socketRunText } from './busEndpoints';

// --- soft patch by port ---------------------------------------------------------------------------
// A big source (a 128-channel Dante card) is one port, not 128 dropdown rows.

// Ports of the soft-patch response for one direction ('in' also lists 'both'), grouped by device.
export function groupPortsByDevice(ports, direction) {
  const want = direction === 'out' ? ['out', 'both'] : ['in', 'both'];
  const groups = new Map();
  for (const p of ports || []) {
    if (!want.includes(p.direction)) continue;
    if (!groups.has(p.device_id)) groups.set(p.device_id, { device_id: p.device_id, device_name: p.device_name, ports: [] });
    groups.get(p.device_id).ports.push(p);
  }
  return [...groups.values()];
}

// The sockets of one port, in socket order, each with the number of the channel that holds it
// (`field` is 'dsp_source' for inputs, 'direct_out' for direct outs; `numbers` maps channel id ->
// channel number).
export function portSockets(sockets, devicePort, field, numbers, names = null) {
  if (!devicePort) return [];
  return (sockets || [])
    .filter((s) => s.device_id === devicePort.device_id && s.port_id === devicePort.port_id)
    .sort((a, b) => a.socket - b.socket)
    .map((s) => {
      const owners = s[`${field}_channel_ids`] || (s[`${field}_channel_id`] ? [s[`${field}_channel_id`]] : []);
      const owner = owners[0] || null;
      const num = owner ? numbers?.get(owner) ?? null : null;
      // an input socket may feed several channels (a split source): `owners` lists them all
      return {
        ...s,
        owner,
        owners,
        shared: owners.length > 1,
        ownerKind: owner ? 'channel' : null,
        ownerNumber: num,
        ownerLabel: owner ? `Ch ${num ?? '?'}` : '',
        // the channel's name, so the grid reads "Kick" and not just "Ch 3" (the first owner of a
        // split source; the badge says there are more); a native stereo strip's two sockets read
        // "Keys L" and "Keys R"
        ownerName: owner ? [String(names?.get(owner) || '').trim(), s[`${field}_side`] || ''].filter(Boolean).join(' ') : '',
      };
    });
}

// --- soft patch targets -----------------------------------------------------------------------
// The soft patch maps three kinds of things to physical sockets. `field` is the API's name for each:
//   dsp_source  a channel's input socket          (targets: channels, input sockets)
//   direct_out  a channel's direct output socket   (targets: channels, output sockets)
//   out_socket  a bus' output socket               (targets: buses / mixes, output sockets)
export const SOFT_FIELDS = {
  dsp_source: { mode: 'in', direction: 'in', idsKey: 'channel_ids', idKey: 'channel_id' },
  direct_out: { mode: 'out', direction: 'out', idsKey: 'channel_ids', idKey: 'channel_id' },
  out_socket: { mode: 'bus', direction: 'out', idsKey: 'bus_ids', idKey: 'bus_id' },
};
export const fieldOfMode = (mode) => ({ in: 'dsp_source', out: 'direct_out', bus: 'out_socket' })[mode] || 'dsp_source';
export const softFieldInfo = (field) => SOFT_FIELDS[field] || SOFT_FIELDS.dsp_source;

// Body of POST .../soft-patch/auto for any target kind.
export function autoPatchBody(field, ids, port, { start = 1, skip = true, dry = false, append = false, shared = false } = {}) {
  const info = softFieldInfo(field);
  return {
    field,
    [info.idsKey]: ids,
    device_id: port.device_id,
    port_id: port.port_id,
    start_socket: Math.max(1, Number(start) || 1),
    skip_taken: !!skip,
    dry_run: !!dry,
    // buses: add an endpoint to each bus instead of replacing its endpoints
    ...(field === 'out_socket' && append ? { append: true } : {}),
    // inputs: reuse sockets other channels already take (a split source)
    ...(field === 'dsp_source' && shared ? { allow_shared: true } : {}),
  };
}

// --- split sources --------------------------------------------------------------------------------
// One input socket may feed several channels (FOH and monitors from the same source, each with its
// own processing). "Ch 3, Ch 4" for the hint text.
export const sharedChannelsText = (sharedWith, prefix = 'Ch') =>
  (sharedWith || []).map((o) => `${prefix} ${o.channel_number ?? '?'}`).join(', ');

// "Ch 3" in front of a label unless the label already starts with it ("Ch 1 L" stays "Ch 1 L").
export function numberedLabel(prefix, number, label) {
  const text = String(label || '').trim();
  const lead = new RegExp(`^${prefix}\\s*${number}(\\D|$)`, 'i');
  if (!text) return `${prefix} ${number}`;
  return lead.test(text) ? text : `${prefix} ${number} ${text}`;
}

// --- soft patch tile grid ------------------------------------------------------------------------
// One tile per channel (or bus): number, name, where it is patched now, stereo pairing and the
// split-source badge, so 48-64+ channels read at a glance instead of as a long list.

// A device name that fits a ~96 px tile: short names stay, a long one keeps its first word when that
// fits, else is cut with an ellipsis ("Allen & Heath AR2412" -> "Allen").
export function shortDeviceName(name, max = 9) {
  const text = String(name || '').trim();
  if (!text) return '?';
  if (text.length <= max) return text;
  const word = text.split(/\s+/)[0];
  if (word.length >= 3 && word.length <= max) return word;
  return `${text.slice(0, Math.max(1, max - 1))}…`;
}

// "AR2412 · 5" for a socket reference; "—" when there is none. `title` is the full text.
export function routingShort(ref, deviceNames, { missing = '?', max = 9 } = {}) {
  if (!ref) return { text: '—', title: '' };
  const full = deviceNames?.get(ref.device_id);
  return {
    text: `${full ? shortDeviceName(full, max) : missing} · ${ref.socket ?? 1}`,
    title: `${full || missing} · ${ref.port_id} #${ref.socket ?? 1}`,
  };
}

// A bus's routing: its first endpoint as "AR2412 · 3–4" and "+1" for each further endpoint.
export function busRoutingShort(bus, deviceNames, { missing = '?', max = 9, out = 'Out' } = {}) {
  const endpoints = (bus?.out_endpoints || []).filter((e) => (e.refs || []).length);
  if (!endpoints.length) return { text: '—', title: '' };
  const first = endpoints[0];
  const full = deviceNames?.get(first.refs[0].device_id);
  const extra = endpoints.length > 1 ? ` +${endpoints.length - 1}` : '';
  return {
    text: `${full ? shortDeviceName(full, max) : missing} · ${socketRunText(first.refs.map((r) => r.socket))}${extra}`,
    title: endpoints.map((e) => endpointLabel(e, deviceNames, { out })).join('  ·  '),
  };
}

const MODE_BADGE = { mono: 'M', stereo: 'ST', lcr: 'LCR' };

// The tile models for the channel (mode 'in' / 'out') or bus ('bus') strips, in the order given.
// `strips` are the merged list+soft-patch rows the panel already builds (dsp_source, direct_out,
// shared_with, *_orphaned, is_stereo_linked, stereo_link_role, stereo_partner_id, out_endpoints, mode).
export function softPatchTiles(strips, { mode = 'in', deviceNames = new Map(), missing = '?', out = 'Out' } = {}) {
  const tiles = (strips || []).map((c) => {
    const isBus = mode === 'bus';
    const field = mode === 'out' ? 'direct_out' : 'dsp_source';
    const routing = isBus
      ? busRoutingShort(c, deviceNames, { missing, out })
      : routingShort(c[field], deviceNames, { missing });
    const shortage = isBus ? endpointShortages(c).length > 0 : false;
    const sharedCount = !isBus && mode === 'in' && c.shared_with?.length ? c.shared_with.length + 1 : 0;
    return {
      id: c.id,
      number: c.channel_number,
      name: String(c.source_label || '').trim(),
      routing: routing.text,
      routingTitle: routing.title,
      patched: isBus ? !!(c.out_endpoints || []).length : !!c[field],
      orphaned: !isBus && !!c[`${field}_orphaned`],
      pair: !isBus && c.is_stereo_linked ? (c.stereo_link_role === 'primary' ? 'L' : 'R') : null,
      partnerId: !isBus && c.is_stereo_linked ? c.stereo_partner_id || null : null,
      bridge: null,
      shared: sharedCount,
      sharedWith: c.shared_with || [],
      modeBadge: isBus ? MODE_BADGE[c.mode] || 'M' : '',
      endpoints: isBus ? (c.out_endpoints || []).length : 0,
      shortage,
    };
  });
  return bridgePairs(tiles);
}

// Mark the two tiles of a linked pair that sit next to each other so they can be drawn joined:
// the left one 'start', the right one 'end'. A pair whose legs are not neighbours in this order
// (filtered out, or split across a page) simply is not bridged.
export function bridgePairs(tiles) {
  const list = tiles || [];
  list.forEach((tile, i) => {
    const next = list[i + 1];
    if (tile.pair === 'L' && next && next.pair === 'R' && tile.partnerId === next.id) {
      tile.bridge = 'start';
      next.bridge = 'end';
    }
  });
  return list;
}

// The tooltip of a soft patch tile: "Ch 5 Kick · AR2412 · in-xlr3 #5 · L (stereo)".
export function softTileTitle(tile, prefix = 'Ch') {
  return [
    `${prefix} ${tile.number}${tile.name ? ` ${tile.name}` : ''}`,
    tile.routingTitle || tile.routing,
    tile.pair ? `${tile.pair} (stereo)` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
