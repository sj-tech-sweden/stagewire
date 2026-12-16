// Workspace helpers: a device typed into the Edit patch dialog.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { isPlotElement, isVirtual } from './core';
import { POWERED_AUDIO_TYPES, signalForType } from './deviceTypes';
import { addConnector, expandGroups, foldDsnakeLinks, isDsnakeGroup, portGroups, portsFromGroups } from './dsnakeLinks';
import { stepPortLabel } from './softPatchFlow';

// --- a device typed into the Edit patch dialog ----------------------------------------------------
// A step's device may be a name that is neither a job device nor a catalog product. It is made into
// a real device with exactly that name when the chain is saved (see ChainDialog). Gear in the middle
// of a path passes signal through, so it gets BOTH an input and an output connector group; a name
// that says what it is ("Snake 16", "Splitter", "Patch panel") also gets the matching type, port
// count and (for passive snakes and patch panels) no power inlet.
export const NEW_DEVICE_PREFIX = 'new:';
export const newDeviceValue = (name) => `${NEW_DEVICE_PREFIX}${String(name || '').trim()}`;
export const isNewDeviceValue = (value) => typeof value === 'string' && value.startsWith(NEW_DEVICE_PREFIX);
export const newDeviceName = (value) => (isNewDeviceValue(value) ? value.slice(NEW_DEVICE_PREFIX.length).trim() : '');

// The job device that already carries exactly this name (case-insensitive), so typing it picks the
// existing one instead of making a duplicate.
export function findDeviceByName(devices, name) {
  const needle = String(name || '').trim().toLowerCase();
  if (!needle) return null;
  return (devices || []).find((d) => String(d.name || '').trim().toLowerCase() === needle) || null;
}

// Type, ports and power for a typed chain device, guessed from its name. Never throws; an unknown
// name is a plain pass-through 'other' device with one XLR in and one out.
export function guessChainDevice(name) {
  const text = String(name || '').trim();
  const lower = text.toLowerCase();
  let device_type = 'other';
  let passive = false;
  if (/split/.test(lower)) {
    device_type = 'split';
    passive = !/active|powered/.test(lower);
  } else if (/patch/.test(lower)) {
    device_type = 'patchbay';
    passive = true;
  } else if (/snake|multicore|multi-core/.test(lower)) {
    device_type = 'analog_stagebox';
    passive = !/digital|dante|dsnake|d-snake|avb|madi/.test(lower);
  } else if (/stagebox|stage box/.test(lower)) {
    device_type = /digital|dante|dsnake|d-snake|avb|madi/.test(lower) ? 'digital_stagebox' : 'analog_stagebox';
  }
  // "Snake 16", "16ch snake", "AR2412" is left alone (a model number, not a channel count)
  const match = lower.match(/(?:^|[^a-z0-9])(\d{1,2})(?:\s*(?:ch|channels?|in|x|-?way))?(?:$|[^a-z0-9])/);
  const count = match && Number(match[1]) >= 2 && Number(match[1]) <= 64 ? Number(match[1]) : 1;
  return {
    device_type,
    count,
    passive,
    ports: [
      { direction: 'in', connector: 'xlr3', count },
      { direction: 'out', connector: 'xlr3', count },
    ],
  };
}

// The create-endpoint body for a typed chain device (see guessChainDevice).
export function newChainDeviceBody(name) {
  const guess = guessChainDevice(name);
  const form = deviceForm(null);
  form.name = String(name || '').trim();
  form.device_type = guess.device_type;
  form.ports = guess.ports;
  if (guess.passive) form.power_inlet = 'none';
  return deviceCreateBody(form);
}

// The device options of a step's picker plus, for typed text that is not an existing device,
// a leading 'Create "<text>"' option (value `new:<text>`), labelled by `label(text)`.
export function chainDeviceOptions(options, needle, label) {
  const text = String(needle || '').trim();
  const lower = text.toLowerCase();
  const matches = (options || []).filter((o) => String(o.label || '').toLowerCase().includes(lower));
  if (!text || (options || []).some((o) => String(o.label || '').trim().toLowerCase() === lower)) return matches;
  return [{ label: label(text), value: newDeviceValue(text), create: true }, ...matches];
}

// Graph ports for a mixer imported from Stockwire. The import yields editor connector groups
// (direction in/out/both); the graph PATCH only accepts ports with an id and an in|out direction,
// so a 'both' group (the GLD-80's etherCON, a dSNAKE port) is expanded to an in and an out port and
// the device's own generic ports are kept. Empty when the product states no connectors.
export const mixerGraphPorts = (groups, existingPorts) =>
  groups?.length ? portsFromGroups(groups, existingPorts, 'mixer') : [];

export const NUMBER_FIELDS = [
  // the box on the stage plot: width and front-to-back depth
  'width_cm',
  'depth_cm',
  'weight_kg',
  'power_w',
  'input_override',
  'output_override',
  'footprint_channels',
  'sensor_width_mm',
  'focal_min_mm',
  'focal_max_mm',
  'max_distance_m',
  'throw_ratio_min',
  'throw_ratio_max',
  'image_aspect_ratio',
  'lens_shift_v_max_pct',
  'lens_shift_h_max_pct',
  'keystone_v_max_deg',
  'keystone_h_max_deg',
];
// How a device takes mains: most gear has an IEC C13 inlet (a detachable cable is needed) or a
// cable attached with a Schuko plug; microphones, passive speakers and the like take none. An empty
// value means the default, IEC C13.
export const POWER_INLETS = [
  { value: 'iec_c13', label: 'IEC C13' },
  { value: 'none', label: 'No power (passive)' },
  { value: 'attached_schuko', label: 'Attached cable, Schuko' },
  { value: 'powercon', label: 'powerCON' },
  { value: 'cee16', label: 'CEE 16 A' },
  { value: 'other', label: 'Other' },
];

export const TEXT_FIELDS = ['fixture_type', 'channel_mode', 'default_gel', 'power_inlet'];

// Shure receiver settings (issue #198, phase 6). Kept in attributes.shure so a receiver created
// from the Device Editor is a *valid* Shure row (the Shure endpoints, shure-routing and Link's
// assignment all read that bag). channel_count also drives the out{n}/rf{n} port template.
export function shureReceiverConfig(form) {
  const raw = form?.shure || {};
  return {
    model: String(raw.model ?? '').trim(),
    ip: String(raw.ip ?? '').trim(),
    port: Number(raw.port) || 2202,
    rf_band: String(raw.rf_band ?? '').trim(),
    channel_count: Math.min(64, Math.max(1, Number(raw.channel_count) || 2)),
    dante: !!raw.dante,
    encryption: !!raw.encryption,
  };
}

// One wired XLR out and one RF in per receiver slot. The rf{n} ports match the derived
// channel_receiver_in edge (backfill.named_port also creates them for older receivers).
export function shureReceiverPorts(channelCount) {
  const n = Math.min(64, Math.max(1, Number(channelCount) || 2));
  const ports = [];
  for (let i = 1; i <= n; i += 1) {
    ports.push({
      id: `out${i}`, direction: 'out', signal: 'audio', connector: 'xlr3',
      channels: 1, label: `Ch ${i}`,
    });
    ports.push({
      id: `rf${i}`, direction: 'in', signal: 'audio', connector: null,
      channels: 1, label: `RF ${i}`,
    });
  }
  return ports;
}

export function deviceForm(node) {
  const attrs = node?.attributes || {};
  const form = {
    name: node?.name || '',
    device_type: node?.kind || 'other',
    notes: node?.notes || '',
    ports: portGroups(node?.ports).map((g) => ({ ...g })),
    // Seed the Shure receiver sub-form from attributes.shure (with create defaults when absent).
    shure: shureReceiverConfig({ shure: attrs.shure }),
    stockwire_product_id: node?.stockwire_product_id ?? null,
    stockwire_product_name: node?.stockwire_product_name ?? null,
  };
  for (const key of [...NUMBER_FIELDS, ...TEXT_FIELDS]) form[key] = attrs[key] ?? null;
  // the own vertical size is a column (placement), not an attribute
  form.size_z_cm = node?.size_z_cm ?? null;
  return form;
}

// PATCH body for an edit: only the form's attributes; the server keeps the others.
export function devicePatch(node, form) {
  const attributes = {};
  for (const key of NUMBER_FIELDS) {
    attributes[key] = form[key] === '' || form[key] == null ? null : Number(form[key]);
  }
  for (const key of TEXT_FIELDS) attributes[key] = form[key] || null;
  // A wireless_receiver's ports are derived from its channel count, not the generic connector
  // groups; write the whole shure bag so the Shure endpoints keep seeing a valid receiver.
  const shure = form.device_type === 'wireless_receiver' ? shureReceiverConfig(form) : null;
  if (shure) attributes.shure = shure;
  return {
    name: form.name,
    kind: form.device_type,
    notes: form.notes,
    attributes,
    ports: shure
      ? shureReceiverPorts(shure.channel_count)
      : portsFromGroups(form.ports, node.ports, form.device_type),
    size_z_cm: form.size_z_cm === '' || form.size_z_cm == null ? null : Number(form.size_z_cm),
    ...(form.stockwire_product_id !== (node.stockwire_product_id ?? null)
      ? { stockwire_product_id: form.stockwire_product_id, stockwire_product_name: form.stockwire_product_name }
      : {}),
  };
}

// Body for the create endpoint, which speaks the legacy field names.
export function deviceCreateBody(form) {
  const body = {
    name: form.name,
    // The backend stores the device type in `kind`; `device_type` is a frontend-only alias the
    // schema ignores, so we must send `kind` or the device comes back unclassified and
    // `is_stagebox`/`is_mixer_device` both return False (which breaks quick-connect). We still
    // echo `device_type` on the body so callers/tests that read the typed alias keep working.
    kind: form.device_type,
    device_type: form.device_type,
    notes: form.notes,
    // The legacy create endpoint (AudioDevicePort) speaks `count`, not `channels`/id, so expand the
    // connector groups into count-shaped ports. (The graph PATCH path uses portsFromGroups for the
    // graph Port schema that needs id + channels + signal.) A digital-transport preset starts
    // unconfigured (count null, by design) — coerce that to 0 so the legacy `int` field still
    // validates; an unconfigured link simply has no sockets until the user sets a count.
    ports: expandGroups(form.ports.filter((p) => p.connector || p.count)).map((g) => ({
      ...g,
      count: g.count ?? 0,
    })),
  };
  if (form.stockwire_product_id) {
    body.stockwire_product_id = form.stockwire_product_id;
    body.stockwire_product_name = form.stockwire_product_name;
  }
  // A channel/video list that minted this device (e.g. an auto-created mixer) travels with it so
  // the backend can link the gear back to the list and the frontend can find it again.
  if (form.sound_list_id) body.sound_list_id = form.sound_list_id;
  if (Number(form.size_z_cm) > 0) body.size_z_cm = Number(form.size_z_cm);
  if (form.video_list_id) body.video_list_id = form.video_list_id;
  if (form.device_type === 'wireless_receiver') {
    body.attributes = { ...(body.attributes || {}), shure: shureReceiverConfig(form) };
  }
  const map = { power_w: 'power_watts' };
  for (const key of [...NUMBER_FIELDS, ...TEXT_FIELDS]) {
    const value = form[key];
    if (value !== null && value !== '' && value !== undefined) body[map[key] || key] = value;
  }
  // Passive source gear (microphones, mic stands, DIs, instruments) takes no power by default;
  // only actively-powered audio boxes keep the inherited IEC C13 inlet. An explicit inlet (e.g. from
  // a product spec) always wins.
  if (
    !body.power_inlet &&
    signalForType(form.device_type) === 'audio' &&
    !POWERED_AUDIO_TYPES.has(form.device_type)
  ) {
    body.power_inlet = 'none';
  }
  return body;
}

// Power tree nodes (sources such as a venue outlet, distros, breakouts and extension cords) are
// edited in the rigging & power editor: they have no power inlet of their own and are not gear.
export const POWER_NODE_KINDS = ['source', 'distro', 'breakout', 'extension'];
export const isPowerNode = (device) => device.domain === 'power' && POWER_NODE_KINDS.includes(device.kind);

export const isGear = (device) => !isVirtual(device) && !isPlotElement(device) && !isPowerNode(device);

// A node that is a fixture: its own fixture node, or a device that carries a DMX patch.
export const isFixtureNode = (device) =>
  device.kind === 'fixture' ||
  device.attributes?.universe != null ||
  device.attributes?.dmx_address != null;

export const fixtureView = (node) => ({
  id: node.id,
  universe: node.attributes?.universe ?? null,
  dmx_address: node.attributes?.dmx_address ?? null,
  footprint: node.attributes?.footprint ?? null,
});

export const fixturesOf = (devices) =>
  devices
    .filter((d) => isFixtureNode(d) && !isPlotElement(d))
    .sort(
      (a, b) =>
        (a.attributes?.universe ?? 1e9) - (b.attributes?.universe ?? 1e9) ||
        (a.attributes?.dmx_address ?? 1e9) - (b.attributes?.dmx_address ?? 1e9) ||
        a.name.localeCompare(b.name),
    );

export const universesOf = (devices) =>
  devices.filter((d) => d.kind === 'dmx_universe').sort((a, b) => a.position - b.position);

// The device feeding a universe: the source of the edge that ends at the universe node.
export const universeSource = (universe, edges) =>
  edges.find(
    (e) => e.dst_device_id === universe.id && e.attributes?.chain === universe.id,
  )?.src_device_id || null;

// The step tree of a universe in the shape the DMX flow diagram draws.
export function dmxTree(universe, edges, devices) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const steps = edges
    .filter((e) => e.attributes?.chain === universe.id && e.attributes?.step_id)
    .map((e) => {
      const a = e.attributes;
      const target = byId.get(e.dst_device_id);
      return {
        id: a.step_id,
        parent: a.parent_id || null,
        position: a.position || 0,
        kind: target && isFixtureNode(target) ? 'fixture' : 'device',
        label: target?.name || '?',
        device_id: e.dst_device_id,
        in_port: a.in_port || '',
        out_port: a.out_port || '',
        connector: a.connector || '',
        notes: a.notes || '',
        children: [],
      };
    })
    .sort((x, y) => x.position - y.position);
  const index = new Map(steps.map((s) => [s.id, s]));
  const roots = [];
  for (const step of steps) {
    const parent = step.parent ? index.get(step.parent) : null;
    (parent ? parent.children : roots).push(step);
  }
  return roots;
}

// Modes of the library type with this name (case-insensitive), for the mode select.
export function modesForType(types, typeName) {
  const wanted = String(typeName || '').trim().toLowerCase();
  const found = (types || []).find((t) => t.name.toLowerCase() === wanted);
  return found ? [...found.modes].sort((a, b) => a.position - b.position) : [];
}

// What choosing a mode does to a fixture row: the mode's name and its footprint.
export const modeAttributes = (mode) => ({ channel_mode: mode.name, footprint: mode.footprint });

// The power tree as rows in display order (a node under its first parent), with its depth.
export function powerTreeRows(nodes) {
  const children = new Map();
  for (const node of nodes) {
    const parent = node.parent_id || null;
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(node);
  }
  const rows = [];
  const seen = new Set();
  const walk = (parent, depth) => {
    for (const node of children.get(parent) || []) {
      if (seen.has(node.id)) continue;
      seen.add(node.id);
      rows.push({ ...node, depth });
      walk(node.id, depth + 1);
    }
  };
  walk(null, 0);
  for (const node of nodes) if (!seen.has(node.id)) rows.push({ ...node, depth: 0 });
  return rows;
}

export const outputsLabel = (outputs, labelOf = (c) => c) =>
  (outputs || []).map((o) => `${o.count}× ${labelOf(o.connector)}${o.phase ? ` ${o.phase}` : ''}`).join(', ');

export const loadStatusColor = (status) =>
  ({ ok: 'positive', warn: 'warning', over: 'negative', unpowered: 'grey' })[status] || 'grey';

// Standard cord lengths (m) an extension is rented or packed in; a needed length is rounded up.
export const CORD_LENGTHS = [2, 5, 10, 15, 20, 25, 30, 50];
export const cordFor = (metres) => CORD_LENGTHS.find((l) => l >= metres) || Math.ceil(metres);

// Feeds on the plot that are longer than a normal cord reaches: the distance between a node and
// what feeds it (another node, or the venue outlet a source is plugged into), in metres. Plot
// positions are stage-relative cm for nodes and outlets alike. A feed that already goes through an
// extension is skipped. Used to suggest the extension cords the plot needs.
export function longFeeds(nodes, outlets, thresholdM = 5) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const outletAt = new Map(outlets.map((o) => [String(o.id), o]));
  const spot = (n) => (n.x_cm != null && n.y_cm != null ? [n.x_cm, n.y_cm] : null);
  const out = [];
  for (const node of nodes) {
    if (node.kind === 'extension' || !node.parent_id) continue;
    const parent = byId.get(node.parent_id);
    if (!parent || parent.kind === 'extension') continue;
    const from = spot(parent) || (parent.venue_outlet_id && outletAt.get(String(parent.venue_outlet_id)) ? [outletAt.get(String(parent.venue_outlet_id)).x_cm, outletAt.get(String(parent.venue_outlet_id)).y_cm] : null);
    const to = spot(node);
    if (!from || !to) continue;
    const metres = Math.hypot(from[0] - to[0], from[1] - to[1]) / 100;
    if (metres > thresholdM) out.push({ node, parent, metres: Math.round(metres * 10) / 10, length: cordFor(metres) });
  }
  return out.sort((a, b) => b.metres - a.metres);
}

// Fill a device form from /stockwire/products/{id}/device-specs and the picked product: name, the
// connectors (added to what is there with the usual "same connector raises the count" rule), the
// power inlet, weight, power and plot footprint. Fields the product does not give are left as they are.
// What the catalog's ``device_class`` means as a device type here. A stagebox is digital when it
// carries a digital transport (dSnake, Dante, ...), otherwise analog; a mixer is a mixer; a personal
// monitor has no type of its own (it stays what the category guessed, usually "other"), what makes
// it work in a dSnake chain is its uplink port. Unknown or absent: no opinion.
export function deviceTypeFromDeviceClass(deviceClass, groups) {
  if (deviceClass === 'mixer') return 'mixer';
  if (deviceClass === 'stagebox') {
    const digital = (groups || []).some((g) => DIGITAL_TRANSPORT_CONNECTORS.has(String(g.connector || '').toLowerCase()));
    return digital ? 'digital_stagebox' : 'analog_stagebox';
  }
  return null;
}
const DIGITAL_TRANSPORT_CONNECTORS = new Set(['dsnake', 'dante', 'aes50', 'avb', 'madi']);

export function fillFormFromSpecs(form, product, specs) {
  form.name = form.name || product.name || specs.name || '';
  form.stockwire_product_id = product.id != null ? String(product.id) : null;
  form.stockwire_product_name = product.name || null;
  for (const group of specs.connector_groups || []) {
    form.ports = addConnector(form.ports, {
      connector: group.connector,
      direction: group.direction,
      count: group.count,
      name: group.name || undefined,
      signal: group.signal || undefined,
      role: group.role || undefined,
      max_cable_m: group.max_cable_m || undefined,
    });
  }
  // A catalog link arrives as an in and an out group; the editor shows it as one link with its own
  // input and output counts.
  if (form.ports.some(isDsnakeGroup)) {
    form.ports = [...form.ports.filter((g) => !isDsnakeGroup(g)), ...foldDsnakeLinks(form.ports.filter(isDsnakeGroup))];
  }
  // The catalog can say what kind of device a product is, which beats guessing from its name.
  const byClass = deviceTypeFromDeviceClass(specs.device_class, specs.connector_groups);
  if (byClass) form.device_type = byClass;
  if (specs.power_inlet) form.power_inlet = specs.power_inlet;
  if (specs.weight_kg) form.weight_kg = specs.weight_kg;
  if (specs.power_watts) form.power_w = specs.power_watts;
  // A product's width and depth become the device's box, so it is drawn at its real size, and its
  // height is the device's own vertical size (size_z_cm, used in 3D).
  if (specs.width_cm) form.width_cm = specs.width_cm;
  if (specs.depth_cm) form.depth_cm = specs.depth_cm;
  if (specs.height_cm) form.size_z_cm = specs.height_cm;
  // Passive source gear (microphones, mic stands, DIs, instruments) takes no power by default.
  // An explicit product spec (e.g. a powered speaker) still wins over this default.
  if (
    !form.power_inlet &&
    signalForType(form.device_type) === 'audio' &&
    !POWERED_AUDIO_TYPES.has(form.device_type)
  ) {
    form.power_inlet = 'none';
  }
  // The same passive source gear carries a single XLR output by default so a patch has somewhere
  // to start; an explicit product spec (its connectors or channel counts) always wins.
  if (
    !form.ports.length &&
    signalForType(form.device_type) === 'audio' &&
    !POWERED_AUDIO_TYPES.has(form.device_type)
  ) {
    form.ports = addConnector(form.ports, { connector: 'xlr3', direction: 'out', count: 1 });
  }
  return form;
}

// The signal-flow tree of a plain chain (an audio bus, a video input or output) for the flow
// diagram, in signal order (#263, section 8): inside a device the signal goes In -> Out, a cable
// goes Out -> In. `steps` are chain-dialog steps (chainForm / videoChainForm). A step takes its
// signal from `parent_index`; without one it follows the previous step, except in a video output
// where a step without a parent starts its own branch (`separateRoots`).
// - Audio steps carry their own sockets: `in_*` where the signal arrives at the step's device and
//   `out_*` where it leaves it.
// - Video steps carry the *cable* into them: `source_*` is the output of the parent device the cable
//   leaves, `input_*` the input of the step's device it arrives at. The parent node therefore shows
//   the outputs its children leave by.
// `sourceLabel` adds a root before the chain (a bus, a video input); `sinkLabel` adds an end node
// after every branch instead (a video output: switcher -> ... -> the output's destination).
export function flowTree(sourceLabel, steps, devices, { separateRoots = false, sinkLabel = null } = {}) {
  const deviceOf = (step) => devices.find((d) => d.id === step?.device_id);
  const parentOf = (step, i) => {
    const parent = step.parent_index;
    return parent == null && !separateRoots && i > 0 ? i - 1 : parent;
  };
  const isVideo = (step) => 'source_port' in step || 'input_port' in step;
  // the outputs each node is left by: an audio step's own `out_*`, plus every video child's `source_*`
  // (`out_label` overrides it: a bus's soft-patched box names every socket the bus leaves by)
  const outs = steps.map((step) =>
    isVideo(step)
      ? []
      : [step.out_label || stepPortLabel(deviceOf(step), step.out_port, step.out_socket)],
  );
  steps.forEach((step, i) => {
    const parent = parentOf(step, i);
    if (!isVideo(step) || parent == null || !steps[parent]) return;
    outs[parent].push(stepPortLabel(deviceOf(steps[parent]), step.source_port, step.source_socket));
  });
  const nodes = steps.map((step, i) => {
    const device = deviceOf(step);
    return {
      id: `step-${i}`,
      // the device node behind the box, so the flow can open it for editing
      device_id: step.device_id || null,
      label: device?.name || '?',
      kind: 'device',
      in_port: stepPortLabel(device, step.in_port || step.input_port, step.in_socket ?? step.input_socket),
      out_port: [...new Set(outs[i].filter(Boolean))].join(', '),
      connector: step.connector || '',
      patch_label: step.patch_label || '',
      ...(step.transport ? { transport: true } : {}),
      children: [],
    };
  });
  const roots = [];
  steps.forEach((step, i) => {
    const parent = parentOf(step, i);
    if (parent != null && steps[parent]) {
      // The output this cable leaves its parent by, so the link names both ends even when the
      // parent box lists several outputs: a video step's own source_*, an audio parent's own out_*
      // (or `from_label`, which a bus flow sets for a box that several hops were merged into).
      const up = steps[parent];
      nodes[i].from_port = isVideo(step)
        ? stepPortLabel(deviceOf(up), step.source_port, step.source_socket)
        : step.from_label || stepPortLabel(deviceOf(up), up.out_port, up.out_socket);
    }
    (parent == null ? roots : nodes[parent].children).push(nodes[i]);
  });
  if (sinkLabel) {
    // every branch ends at the destination, as the graph draws it (leaf -> output node)
    nodes
      .filter((node) => !node.children.length)
      .forEach((node, i) => {
        node.children.push({
          id: `sink-${i}`,
          label: sinkLabel,
          kind: 'destination',
          in_port: '',
          out_port: '',
          connector: '',
          children: [],
        });
      });
  }
  if (!sourceLabel) return roots;
  return [{ id: 'source', label: sourceLabel, kind: 'source', in_port: '', out_port: '', connector: '', children: roots }];
}
