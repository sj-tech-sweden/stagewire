// Workspace helpers: dSnake links in the device editor.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { VIDEO_PORT_FIELDS } from '../videoDeviceTemplates';
import { CONNECTOR_CHOICES, signalForType, slug } from './deviceTypes';

// --- dSnake links in the device editor -------------------------------------------------------------
// A dSnake port is edited in its own section in plain words instead of as a generic connector row
// (direction / connector / name / count). Each kind is one physical link; its role is what the
// chain model needs (api/app/domains/audio/dsnake.py): an uplink attaches the box to the console or
// to the box before it, a downlink offers a chain to the next box, a monitor feeds a personal
// monitor (ME). The three kinds below are what the editor offers; `forMixer` is the one a console
// has.
export const DSNAKE_KINDS = [
  { role: 'uplink', name: 'dSnake', forMixer: false },
  { role: 'downlink', name: 'dSnake Expander', forMixer: true },
  { role: 'monitor', name: 'Monitor', forMixer: false },
];
export const isDsnakeGroup = (g) => String(g?.connector || '').toLowerCase() === 'dsnake';

// The link a "kind" adds: a two-way link (the editor folds the in/out pair into one row) with no
// patchable sockets of its own, named for what it is.
export const dsnakeLinkGroup = (role, name) => ({
  direction: 'both',
  connector: 'dsnake',
  count: null,
  signal: 'data',
  name: name || DSNAKE_KINDS.find((k) => k.role === role)?.name || 'dSnake',
  role,
  // inputs (stage to console) and outputs (console to stage) are counted separately
  count_in: null,
  count_out: null,
});

// The name a new link gets, from what the device already has. A console's first dSnake port is just
// "dSnake" and the second is its "dSnake Expander" (the console has no expander until it has a
// dSnake); a box names its links by kind (dSnake to the console, dSnake Expander for the next box,
// Monitor). Further links of a kind are numbered. ``existing`` is the device's current dSnake links.
export function dsnakeDefaultName(role, { mixer = false, existing = [] } = {}) {
  if (role === 'monitor') {
    const n = existing.filter((g) => g.role === 'monitor').length;
    return n ? `Monitor ${n + 1}` : 'Monitor';
  }
  if (mixer) {
    const n = existing.filter((g) => g.role !== 'monitor').length;
    return n === 0 ? 'dSnake' : n === 1 ? 'dSnake Expander' : `dSnake ${n + 1}`;
  }
  const base = role === 'downlink' ? 'dSnake Expander' : 'dSnake';
  const n = existing.filter((g) => g.role === role).length;
  return n ? `${base} ${n + 1}` : base;
}

export const CONNECTOR_PRESETS = [
  { label: 'XLR ×8 in', connector: 'xlr3', direction: 'in', count: 8 },
  { label: 'XLR ×8 out', connector: 'xlr3', direction: 'out', count: 8 },
  { label: 'Speakon ×4 out', connector: 'speakon', direction: 'out', count: 4 },
  // Digital transports are the *basis* of the soft patch, not a socket: a transport preset starts
  // as an unconfigured link (count null) with no patchable socket. The user sets the channel count
  // (and an optional name like "dSnake" / "dSnake Expander") so the per-channel sockets appear.
  { label: 'Dante', connector: 'dante', direction: 'both', count: null, signal: 'data' },
  { label: 'AES50', connector: 'aes50', direction: 'both', count: null, signal: 'data' },
  { label: 'AVB', connector: 'avb', direction: 'both', count: null, signal: 'data' },
  { label: 'MADI', connector: 'madi', direction: 'both', count: null, signal: 'data' },
  { label: 'Ethernet', connector: 'ethernet', direction: 'both', count: null, signal: 'data' },
  { label: 'SDI in', connector: 'sdi', direction: 'in', count: 1 },
  { label: 'SDI out', connector: 'sdi', direction: 'out', count: 1 },
  { label: 'HDMI in', connector: 'hdmi', direction: 'in', count: 1 },
  { label: 'HDMI out', connector: 'hdmi', direction: 'out', count: 1 },
  { label: 'DMX in', connector: 'dmx', direction: 'in', count: 1 },
  { label: 'DMX out', connector: 'dmx', direction: 'out', count: 1 },
  { label: 'powerCON in', connector: 'powercon', direction: 'in', count: 1 },
  { label: 'powerCON out', connector: 'powercon', direction: 'out', count: 1 },
];

export const connectorLabel = (value) =>
  CONNECTOR_CHOICES.find((c) => c.value === String(value || '').toLowerCase())?.label || value || '';

// Add a preset to a list of groups: bump the count of the same connector and direction, else append.
// Named groups (e.g. a "dSnake" base and a "dSnake Expander") are never merged, so the user can
// model several physical connections that share a connector.
export function addConnector(groups, preset) {
  const key = String(preset.connector).toLowerCase();
  const hit = groups.find(
    (g) =>
      String(g.connector).toLowerCase() === key &&
      g.direction === preset.direction &&
      !g.name &&
      !g.role &&
      !preset.name &&
      !preset.role,
  );
  if (!hit)
    return [
      ...groups,
      {
        direction: preset.direction,
        connector: key,
        count: preset.count,
        signal: preset.signal,
        name: preset.name || undefined,
        // dSnake chain capabilities (see api/app/domains/audio/dsnake.py), only when given
        ...(preset.role ? { role: preset.role } : {}),
        ...(preset.max_cable_m ? { max_cable_m: preset.max_cable_m } : {}),
      },
    ];
  return groups.map((g) => (g === hit ? { ...g, count: (g.count || 0) + (preset.count || 0) } : g));
}

// Copy a port's video-only metadata (issue #195) onto an editor group / graph port, but ONLY when
// the value is set. Old ports have no such keys at all, and emitting `null` keys for them would
// rewrite every stored port on the next save (the backend omits unset optionals from JSON).
const withVideoPortFields = (target, source) => {
  for (const key of VIDEO_PORT_FIELDS) {
    const value = source?.[key];
    if (value !== undefined && value !== null && value !== '') target[key] = value;
  }
  return target;
};

// Connector groups the editor shows: the ports that carry a connector or a channel count, with a
// matching in/out pair folded into one 'both' group. The video metadata is carried along so the
// DeviceDialog round-trip (portGroups -> expandGroups -> portsFromGroups) does not silently drop
// the protocol/role/binding a template device was created with.
export function portGroups(ports) {
  // dSnake links are folded apart from the rest: a link keeps its inputs and its outputs as two
  // separate counts (they are rarely equal: a box has 24 mic inputs and 12 returns)
  const all = ports || [];
  const dsnake = foldDsnakeLinks(
    all
      .filter((p) => String(p.connector || '').toLowerCase() === 'dsnake')
      .map((p) => ({
        direction: p.direction,
        connector: 'dsnake',
        count: p.channels || 0,
        name: p.label || null,
        signal: p.signal || null,
        ...(p.role ? { role: p.role } : {}),
        ...(p.max_cable_m ? { max_cable_m: p.max_cable_m } : {}),
      })),
  );
  const groups = all
    .filter((p) => String(p.connector || '').toLowerCase() !== 'dsnake')
    .filter((p) => p.connector || p.channels)
    .map((p) =>
      withVideoPortFields(
        {
          direction: p.direction,
          connector: p.connector || '',
          count: p.channels || 0,
          name: p.label || null,
          signal: p.signal || null,
          ...(p.role ? { role: p.role } : {}),
          ...(p.max_cable_m ? { max_cable_m: p.max_cable_m } : {}),
        },
        p,
      ),
    );
  const folded = [];
  const used = new Set();
  groups.forEach((g, i) => {
    if (used.has(i)) return;
    const mate = groups.findIndex(
      (o, j) =>
        j > i &&
        !used.has(j) &&
        o.direction !== g.direction &&
        o.connector === g.connector &&
        o.count === g.count &&
        (o.name || null) === (g.name || null) &&
        (o.role || null) === (g.role || null) &&
        // Two video ports can share a connector/count but differ in protocol or role. Folding them into one 'both' group would keep only one port's metadata, so the
        // whole video field set is part of the mate key.
        VIDEO_PORT_FIELDS.every((key) => (o[key] ?? null) === (g[key] ?? null)),
    );
    if (mate === -1) {
      folded.push(g);
    } else {
      used.add(mate);
      folded.push({ ...g, direction: 'both' });
    }
  });
  return [...folded, ...dsnake];
}

// dSnake groups as links: an in and an out group with the same name and role become one 'both' link
// carrying `count_in` (inputs: stage to console) and `count_out` (outputs: console to stage). A
// lone in or out group becomes a link with just that side, so every link has both ports and a
// stagebox can always be cabled by its out port (the quick-connect needs one).
export function foldDsnakeLinks(groups) {
  const links = new Map();
  for (const g of groups) {
    const key = `${g.name || ''}|${g.role || ''}`;
    const link = links.get(key) || {
      direction: 'both',
      connector: 'dsnake',
      count: null,
      signal: g.signal || 'data',
      name: g.name || null,
      count_in: null,
      count_out: null,
      ...(g.role ? { role: g.role } : {}),
    };
    if (g.max_cable_m && !link.max_cable_m) link.max_cable_m = g.max_cable_m;
    // 'both' (an older link with one shared count) fills both sides
    if (g.direction === 'in' || g.direction === 'both') link.count_in = (link.count_in || 0) + (g.count || 0) || null;
    if (g.direction === 'out' || g.direction === 'both') link.count_out = (link.count_out || 0) + (g.count || 0) || null;
    links.set(key, link);
  }
  return [...links.values()];
}

// Groups as plain in/out groups (a 'both' group becomes two), the form the create endpoint takes.
// The interface `name` is carried as `label` so the resulting ports/soft-patch sockets are named.
// Spreading `...g` on every branch is what keeps the video-only port fields (protocol, role, ...)
// alive through the round-trip: a 'both' group simply gives both halves the
// same metadata. See withVideoPortFields in portGroups for where they enter the group.
export const expandGroups = (groups) =>
  groups.flatMap((g) =>
    g.direction === 'both' && ('count_in' in g || 'count_out' in g)
      ? [
          { ...g, direction: 'in', count: g.count_in ?? null, label: g.name || '' },
          { ...g, direction: 'out', count: g.count_out ?? null, label: g.name || '' },
        ]
      : g.direction === 'both'
      ? [
          { ...g, direction: 'in', label: g.name || '' },
          { ...g, direction: 'out', label: g.name || '' },
        ]
      : [{ ...g, label: g.name || '' }],
  );

// Graph ports for a set of connector groups, keeping the device's own generic ports as they are.
export function portsFromGroups(groups, existing, type) {
  const generic = (existing || []).filter((p) => !p.connector && !p.channels);
  const seen = new Set(generic.map((p) => p.id));
  const signal = signalForType(type);
  const fromGroups = expandGroups(groups).map((g) => {
    const base = `${g.direction}-${slug(g.connector)}`;
    let id = base;
    for (let n = 2; seen.has(id); n += 1) id = `${base}-${n}`;
    seen.add(id);
    return withVideoPortFields(
      {
        id,
        direction: g.direction,
        signal: g.signal || signal,
        connector: g.connector ? g.connector.toLowerCase() : null,
        channels: g.count || null,
        label: g.label || '',
        ...(g.role ? { role: g.role } : {}),
        ...(g.max_cable_m ? { max_cable_m: g.max_cable_m } : {}),
      },
      g,
    );
  });
  return [...fromGroups, ...generic];
}
