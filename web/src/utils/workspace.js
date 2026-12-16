// Relative, not '@/': e2e/unit specs import this file in plain Node, where the alias is unknown.
import { positiveDecimal } from './decimal';
import { gearPresetForDevice } from './plotObjects';
import { VIDEO_PORT_FIELDS } from './videoDeviceTemplates';

export const DOMAINS = ['audio', 'lighting', 'video', 'power'];

export const DOMAIN_SIGNAL = { audio: 'audio', lighting: 'dmx', video: 'video', power: 'power' };

export function stockwireAssetOf(device) {
  const attributes = device?.attributes || {};
  // Read the old attribute for existing bindings; new writes use stockwire_device_id.
  const canonicalId = device?.stockwire_device_id || null;
  const code =
    attributes.stockwire_asset_code ||
    attributes.stockwire_asset_id ||
    canonicalId ||
    null;
  const tag = attributes.stockwire_asset_tag || null;
  const serial = attributes.stockwire_asset_serial || null;
  const barcode = attributes.stockwire_asset_barcode || null;
  const qrCode = attributes.stockwire_asset_qr_code || null;
  const rfid = attributes.stockwire_asset_rfid || null;
  return {
    isBound: Boolean(canonicalId || code || tag || serial || barcode || qrCode || rfid),
    canonicalId: canonicalId == null ? null : String(canonicalId),
    code,
    tag,
    serial,
    barcode,
    qrCode,
    rfid,
    description: attributes.stockwire_asset_description || null,
  };
}

export const SIGNAL_COLOR = {
  audio: '#35A853',
  dmx: '#F2C037',
  video: '#31CCEC',
  power: '#C10015',
  data: '#9E9E9E',
};

const CATEGORY_RULES = [
  ['power', /power|distro|cable reel|socapex|powercon|transformer/i],
  ['lighting', /light|fixture|dmx|par\b|moving|led bar|strobe|haze|fog/i],
  ['video', /video|camera|led wall|projector|screen|sdi|hdmi|switcher|monitor tv|display/i],
  // "Speakers" is the Stockwire category for DXS15 subs and mains alike; allow the less common
  // category names too so a cabinet never lands in the "other" domain with no audio ports.
  ['audio', /audio|mic|speaker|subwoofer|loudspeaker|högtalare|mixer|console|stagebox|snake|di box|amp|monitor|wireless|sound|headphone/i],
];

export function domainForCategory(category) {
  const text = String(category || '');
  const hit = CATEGORY_RULES.find(([, rule]) => rule.test(text));
  return hit ? hit[0] : 'other';
}

const PRODUCT_DIRECTIONS = { in: 'in', input: 'in', out: 'out', output: 'out', both: 'both', io: 'both', bidirectional: 'both' };

// Connector groups from a Stockwire product's specs.connectors, the same tolerant reading as
// api/app/domains/audio/device_specs.py (see docs/stockwire-integration-spec.md section 3.10): a
// list of names, or of {connector, direction, count}. Returns editor groups (direction in, out or both).
export function connectorGroupsFromProduct(product) {
  const raw = product?.specs?.connectors;
  const groups = [];
  if (Array.isArray(raw)) {
    for (const entry of raw) {
      const item = typeof entry === 'string' ? { connector: entry } : entry;
      if (!item || typeof item !== 'object') continue;
      const name = String(item.connector || item.type || item.name || '').trim().toLowerCase();
      if (!name) continue;
      const count = Number.parseInt(item.count, 10);
      groups.push({
        direction: PRODUCT_DIRECTIONS[String(item.direction || '').toLowerCase()] || 'both',
        connector: name,
        count: count >= 1 ? count : 1,
        signal: ['audio', 'video', 'dmx', 'power', 'data'].includes(item.signal) ? item.signal : null,
      });
    }
  }
  // Structured digital links (dSnake/Dante/AES50/AVB/MADI) carry separate in/out channel counts and
  // an optional interface name — expand them into real sockets so an imported digital stagebox or
  // mixer actually gains the dSnake channels (mirrors api/app/domains/audio/device_specs.py).
  groups.push(...digitalIoGroupsFromProduct(product));
  return groups;
}

// Expand a product's structured digital links into connector groups. Returns [] when there is no
// such block, so callers can treat it as optional. Each protocol becomes an `in` and/or `out`
// group with the channel counts and an optional name (e.g. "dSnake", "dSnake Expander").
export function digitalIoGroupsFromProduct(product) {
  const specs = product?.specs;
  if (!specs || typeof specs !== 'object') return [];
  const out = [];
  const blocks = [];
  if (Array.isArray(specs?.stagebox?.digital_io)) blocks.push(specs.stagebox.digital_io);
  if (Array.isArray(specs?.mixer?.expansion_ports)) blocks.push(specs.mixer.expansion_ports);
  for (const ports of blocks) {
    for (const port of ports) {
      if (!port || typeof port !== 'object') continue;
      const protocol = String(port.protocol || '').trim().toLowerCase();
      if (!protocol) continue;
      const signal = NETWORK_CONNECTORS.has(protocol) ? 'data' : 'audio';
      const name = String(port.name || '').trim() || undefined;
      const chIn = Number.parseInt(port.channels_in ?? port.max_channels_in, 10);
      const chOut = Number.parseInt(port.channels_out ?? port.max_channels_out, 10);
      if (chIn >= 1) out.push({ connector: protocol, direction: 'in', count: chIn, signal, name });
      if (chOut >= 1) out.push({ connector: protocol, direction: 'out', count: chOut, signal, name });
    }
  }
  return out;
}

export function deviceFromProduct(product, { parentId = null } = {}) {
  const attributes = {};
  const watts = positiveDecimal(product.power_consumption_watts);
  if (watts) attributes.power_w = watts;
  const kilos = positiveDecimal(product.weight_kg);
  if (kilos) attributes.weight_kg = kilos;
  // The product's footprint on the plan is its width and depth (width_cm / depth_cm attributes),
  // and Stockwire's height is the device's own vertical size (the size_z_cm column, #269 phase 4).
  // Stockwire sends the numbers as strings, with a point ("45.50") or a decimal comma ("45,5"),
  // and 0 / null for unknown, which must not become a zero-sized box (see utils/decimal.js).
  const widthCm = positiveDecimal(product.width_cm ?? product.specs?.width_cm);
  const depthCm = positiveDecimal(product.depth_cm ?? product.specs?.depth_cm);
  if (widthCm) attributes.width_cm = widthCm;
  if (depthCm) attributes.depth_cm = depthCm;
  const heightCm = positiveDecimal(product.height_cm ?? product.specs?.height_cm);
  const domain = domainForCategory(product.category);
  const inlet = String(product.specs?.power_inlet || '').trim().toLowerCase();
  if (inlet) attributes.power_inlet = inlet;
  // Passive source gear (microphones, mic stands, DIs, instruments) takes no power by default.
  // An explicit product spec (e.g. a powered speaker) wins; clearly-powered categories (amplifiers,
  // active/powered boxes) are left for the user to set rather than assumed passive.
  else if (domain === 'audio' && !/amplif|powered|active/i.test(String(product.category || '')))
    attributes.power_inlet = 'none';
  // The same passive source gear carries a single XLR output by default; an explicit product spec
  // (its connectors or channel counts) still wins.
  const specGroups = connectorGroupsFromProduct(product).map((g) => ({
    ...g,
    signal: g.signal || DOMAIN_SIGNAL[domain] || 'audio',
  }));
  if (
    !specGroups.length &&
    domain === 'audio' &&
    !/amplif|powered|active|mixer|console|stagebox|split|patchbay/i.test(String(product.category || ''))
  ) {
    specGroups.push({ connector: 'xlr3', direction: 'out', count: 1, signal: 'audio' });
  }
  return {
    domain,
    kind: product.category || '',
    name: product.name || product.sku || 'Item',
    attributes,
    ports: portsFromGroups(specGroups, [], ''),
    case_parent_id: parentId,
    stockwire_product_id: product.id != null ? String(product.id) : null,
    stockwire_product_name: product.name || null,
    stockwire_device_id: product.device_id != null ? String(product.device_id) : null,
    stockwire_booked: product.booked ?? null,
    ...(heightCm ? { size_z_cm: heightCm } : {}),
  };
}

export function edgeRows(edges, devices) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  return edges.map((e) => {
    const source = byId.get(e.src_device_id);
    const destination = byId.get(e.dst_device_id);
    const attributes = e.attributes || {};
    return {
      id: e.id,
      signal: e.signal,
      srcId: e.src_device_id,
      dstId: e.dst_device_id,
      from: source?.name || '?',
      fromPort: portLabelOf(source, e.src_port, attributes.src_socket || null),
      to: destination?.name || '?',
      toPort: portLabelOf(destination, e.dst_port, attributes.dst_socket || null),
      patchLabel: attributes.patch_label || '',
      connector: attributes.connector || '',
      routeLabel: [attributes.patch_label, attributes.connector].filter(Boolean).join(' · '),
      channels: e.channels,
      phase: e.phase,
      cableLabel: e.cable_label,
      revision: e.revision,
    };
  });
}

export function layerOf(device) {
  return DOMAINS.includes(device.domain) ? device.domain : 'other';
}

export function visibleOnLayers(device, layers) {
  const layer = layerOf(device);
  return layer === 'other' || layers[layer] !== false;
}

export function phaseStatus(loads, limitWatts = loads?.limit_w || 3680) {
  const levelFor = (watts) => (watts > limitWatts ? 'over' : watts > limitWatts * 0.8 ? 'warn' : 'ok');
  return {
    L1: { watts: loads.L1 || 0, level: levelFor(loads.L1 || 0) },
    L2: { watts: loads.L2 || 0, level: levelFor(loads.L2 || 0) },
    L3: { watts: loads.L3 || 0, level: levelFor(loads.L3 || 0) },
    imbalanceLevel: (loads.imbalance_pct || 0) > 30 ? 'warn' : 'ok',
  };
}

export function catalogQuery({ q, categories = [], manufacturers = [], jobId, skip = 0, limit = 50 }) {
  const params = new URLSearchParams();
  if (q) params.set('q', q);
  categories.forEach((c) => params.append('category', c));
  manufacturers.forEach((m) => params.append('manufacturer', m));
  if (jobId) params.set('job_id', jobId);
  params.set('skip', String(skip));
  params.set('limit', String(limit));
  return params;
}

export function needsBookingRequest(device) {
  return Boolean(device.stockwire_product_id) && device.stockwire_booked === false;
}

const norm = (value) => String(value || '').toLowerCase();

function connectorsFit(a, b) {
  return !a || !b || norm(a) === norm(b);
}

// Pick the first output port of src and input port of dst that can carry the same
// signal over a mating connector. Returns null when nothing fits.
export function suggestPorts(src, dst) {
  const outs = (src?.ports || []).filter((p) => p.direction === 'out');
  const ins = (dst?.ports || []).filter((p) => p.direction === 'in');
  for (const out of outs) {
    for (const input of ins) {
      const signalOk = !out.signal || !input.signal || out.signal === input.signal;
      if (signalOk && connectorsFit(out.connector, input.connector)) {
        return {
          srcPort: out.id,
          dstPort: input.id,
          signal: out.signal || input.signal || DOMAIN_SIGNAL[src.domain] || 'audio',
        };
      }
    }
  }
  return null;
}

// Map a pointer position inside the canvas host to canvas centimetres.
export function dropPosition(clientX, clientY, rect, zoom, grid = 10) {
  const snap = (v) => Math.max(0, Math.round(v / zoom / grid) * grid);
  return { x: snap(clientX - rect.left), y: snap(clientY - rect.top) };
}

export const PRODUCT_MIME = 'application/x-stagewire-products';

// Nodes that stand for list rows or chain ends, not for gear on the stage.
export const VIRTUAL_KINDS = new Set([
  'channel',
  'channel_list',
  'output',
  'video_input',
  'video_destination',
  'video_list',
  'rigging_point',
  'dmx_universe',
]);

export const isVirtual = (device) => VIRTUAL_KINDS.has(device.kind);

// Gear is drawn as a box in cm on the plot (a plot element has its own width and height); the
// size can be set per device (attributes width_cm/depth_cm) and scaled for the whole canvas.
export const DEVICE_BOX_CM = { w: 60, h: 30 };
const MIN_BOX_PX = { w: 28, h: 16 };

export const isPlotElement = (device) => device.kind === 'plot_element';

// How far (stage cm) a duplicate lands from the object it was copied from, so the copy is visible
// and not hidden underneath it. Repeated duplicates of the copy step further each time.
export const DUPLICATE_OFFSET_CM = 40;

// The create payload for a copy of `device`: same kind, size, rotation, level, 3D placement, notes,
// ports and settings,
// placed `DUPLICATE_OFFSET_CM` down and right of the original. Nothing that identifies one physical
// unit is carried over: the booked Stockwire unit, a scanned asset's code/tag/serial/barcode, the
// old row id and NetBox link would otherwise make two objects claim the same real thing. Cables
// are not copied either (a copy starts unconnected), and neither are a plot item's channels: a
// channel belongs to one item only (issue #322), and a second drum kit is a second set of inputs,
// not the first kit's. Virtual nodes (channels, lists, buses) are not placeable objects, so they
// are not duplicated here.
const NOT_COPIED = ['legacy_id', 'legacy_ref', 'linked_channel_id', 'linked_channel_ids'];
export function duplicateDevicePayload(device, name) {
  const attributes = Object.fromEntries(
    Object.entries(device.attributes || {}).filter(
      ([key]) => !/^(stockwire_asset_|netbox_)/.test(key) && !NOT_COPIED.includes(key),
    ),
  );
  const placed = device.canvas_x_cm != null && device.canvas_y_cm != null;
  return {
    domain: device.domain,
    kind: device.kind || '',
    name,
    notes: device.notes || '',
    position: device.position || 0,
    attributes: JSON.parse(JSON.stringify(attributes)),
    ports: JSON.parse(JSON.stringify(device.ports || [])),
    canvas_x_cm: placed ? device.canvas_x_cm + DUPLICATE_OFFSET_CM : null,
    canvas_y_cm: placed ? device.canvas_y_cm + DUPLICATE_OFFSET_CM : null,
    canvas_rotation: device.canvas_rotation || 0,
    // the rest of its place (#269): its floor and its 3D placement columns (a speaker's tilt and
    // height live here, not in attributes, so leaving them out would level and lower the copy)
    canvas_level: device.canvas_level ?? null,
    canvas_elevation_cm: device.canvas_elevation_cm ?? null,
    size_z_cm: device.size_z_cm ?? null,
    canvas_pitch: Number(device.canvas_pitch) || 0,
    canvas_roll: Number(device.canvas_roll) || 0,
    stockwire_product_id: device.stockwire_product_id || null,
    stockwire_product_name: device.stockwire_product_name || null,
  };
}

// Devices that already appear on the plot through an element are drawn as that element.
export function devicesShownAsElements(edges) {
  return new Set(
    edges
      .filter((e) => e.signal === 'link' && e.attributes?.role === 'device')
      .map((e) => e.dst_device_id),
  );
}

// What the stage plot draws, shared by the editor and the crew view so they cannot drift apart:
// every placed node that is not virtual (channels, buses, lists) and is not a device drawn through
// its plot element. Plot elements (presets, benches, risers) are included. The editor narrows this
// further by its layer toggles.
export function plotDevicesFor(devices, edges) {
  const shown = devicesShownAsElements(edges);
  return devices.filter(
    (d) => !isVirtual(d) && !shown.has(d.id) && d.canvas_x_cm != null && d.canvas_y_cm != null,
  );
}

// Element node id -> "kind name" of the device it is linked to: the most specific clue for
// auto-guessing a legacy item's icon. Link edges are deliberately not drawn on the canvas, so these
// hints are passed to it separately.
export function deviceHintsFor(devices, edges) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const hints = {};
  for (const e of edges) {
    if (e.signal !== 'link' || e.attributes?.role !== 'device') continue;
    const d = byId.get(e.dst_device_id);
    if (d) hints[e.src_device_id] = `${d.kind || ''} ${d.name || ''}`.trim();
  }
  return hints;
}

// A device drawn on the plot as an element (its link edge) has no box of its own, so a cable to it
// is anchored at the element's position: the element is returned under the device's id. These are
// used only to place cable ends, never drawn as devices.
export function cableAnchorsFor(devices, edges) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const anchors = [];
  for (const e of edges) {
    if (e.signal !== 'link' || e.attributes?.role !== 'device') continue;
    const element = byId.get(e.src_device_id);
    const device = byId.get(e.dst_device_id);
    if (!element || !device || element.canvas_x_cm == null || element.canvas_y_cm == null) continue;
    anchors.push({ ...element, id: device.id });
  }
  return anchors;
}

// The device a plot element stands for (its `link` edge with role "device"), or null. A tap on an
// element in the read-only crew map opens that device.
export function linkedDeviceIdOf(elementId, edges) {
  const e = edges.find(
    (edge) => edge.signal === 'link' && edge.attributes?.role === 'device' && edge.src_device_id === elementId,
  );
  return e ? e.dst_device_id : null;
}

// The reverse of linkedDeviceIdOf: the id of the plot element a device is drawn through, or the
// device's own id when it has none. The crew map selects the device (so its inspector opens) but
// draws only the element, so the highlight has to be put on the element's id.
export function drawnIdOf(deviceId, edges) {
  if (!deviceId) return deviceId;
  const e = edges.find(
    (edge) => edge.signal === 'link' && edge.attributes?.role === 'device' && edge.dst_device_id === deviceId,
  );
  return e ? e.src_device_id : deviceId;
}

// The size (cm) a device is drawn at when it has none of its own: a plot element is 60 x 60; other
// gear takes the size of the "Add gear" preset it matches, else the plain DEVICE_BOX_CM. A size
// stored on the device (width_cm / depth_cm, from Stockwire's specs or set by hand) always wins:
// callers only use this where that attribute is empty.
export function defaultBoxCm(device) {
  if (isPlotElement(device)) return { w: 60, h: 60 };
  const gear = gearPresetForDevice(device);
  return gear ? { w: gear.w, h: gear.h } : DEVICE_BOX_CM;
}

export function boxFor(device, zoom, scale = 1) {
  const attrs = device.attributes || {};
  const fallback = defaultBoxCm(device);
  const factor = isPlotElement(device) ? 1 : scale;
  return {
    w: Math.max(MIN_BOX_PX.w, (attrs.width_cm || fallback.w) * factor * zoom),
    h: Math.max(MIN_BOX_PX.h, (attrs.depth_cm || fallback.h) * factor * zoom),
  };
}

// Where a gear device that is converted into a plot element ends up. The device is already on the
// plan (position, turn and box size), so the element keeps all of that and only the missing pieces
// come from elsewhere: the type's default size and turn, and `centre` when the device was never
// placed. Converting used to drop the element at the stage centre in the type's default size,
// which moved and resized a speaker the user had already laid out.
export function convertedElementPlacement(device, gear, centre) {
  const placed = device.canvas_x_cm != null && device.canvas_y_cm != null;
  const attrs = device.attributes || {};
  // a device with no stored size is drawn at its default box (defaultBoxCm), so that is the size to keep
  const fallback = placed ? defaultBoxCm(device) : { w: gear.w || 60, h: gear.h || 60 };
  return {
    position_x: placed ? device.canvas_x_cm : centre.x,
    position_y: placed ? device.canvas_y_cm : centre.y,
    rotation: placed ? device.canvas_rotation || 0 : (gear.rotation ?? 0),
    width_cm: Number(attrs.width_cm) > 0 ? Number(attrs.width_cm) : fallback.w,
    depth_cm: Number(attrs.depth_cm) > 0 ? Number(attrs.depth_cm) : fallback.h,
    ...(attrs.stack_order ? { stack_order: Number(attrs.stack_order) } : {}),
  };
}

// An item can be turned to any angle (a speaker aimed at the audience is turned 180 degrees), but its
// icon and label must stay right way up. The box and the facing chevron keep turning (they show the
// aim); the icon and the label are turned back by exactly the same angle about the box centre.
export function uprightTurn(rotation) {
  const turn = Number(rotation) || 0;
  return turn === 0 ? 0 : -turn;
}

// Seen from the screen, a box turned about a quarter turn is as wide as it is tall and as tall as it
// is wide. The icon and label are laid out in that box, so they use its swapped sides: otherwise a
// long, thin item turned 90 degrees would wrap its label at the length it has lying down.
export function isSidewaysTurn(rotation) {
  const turn = ((((Number(rotation) || 0) % 180) + 180) % 180);
  return turn > 45 && turn < 135;
}

// Plot elements rotate about their top-left corner, like Konva groups do.
export function centerOf(device, zoom, scale = 1) {
  const { w, h } = boxFor(device, zoom, scale);
  const theta = ((device.canvas_rotation || 0) * Math.PI) / 180;
  return [
    device.canvas_x_cm * zoom + (w / 2) * Math.cos(theta) - (h / 2) * Math.sin(theta),
    device.canvas_y_cm * zoom + (w / 2) * Math.sin(theta) + (h / 2) * Math.cos(theta),
  ];
}

// Where a device stands, in venue cm: the centre of its box (turned with it) plus the stage offset.
// This is the spot the level questions (utils/surfaces.js: which floor, is it under the deck) are
// asked about, so an item half over the deck edge counts by its middle.
export function venueSpotOf(device, frame, scale = 1) {
  const [x, y] = centerOf(device, 1, scale);
  return [x + (frame?.stageX || 0), y + (frame?.stageY || 0)];
}

// Role of the link a plot element makes to the node it is dropped on.
export function linkRoleFor(target) {
  if (target.kind === 'channel') return 'channel';
  if (target.kind === 'video_input') return 'video_input';
  if (target.domain === 'power' && target.kind !== 'plot_element') return 'power_node';
  return 'device';
}

// The edge that feeds a universe node is its source, not one of its steps.
const isUniverseSource = (node, edge) =>
  node.kind === 'dmx_universe' && edge.dst_device_id === node.id;

// Names of the devices a channel or output chain passes through, in order.
// The device nodes a chain passes through, in order (a step whose device is gone is left out).
// Used for the clickable device chips next to a chain, so the gear can be edited from the list.
export function chainDevices(node, edges, devices) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const steps = [];
  for (const edge of edges) {
    const attrs = edge.attributes || {};
    if (attrs.chain !== node.id || isUniverseSource(node, edge)) continue;
    if (node.kind === 'channel') {
      const deviceId = edge.src_device_id === node.id ? edge.dst_device_id : edge.src_device_id;
      steps.push({ position: attrs.position || 0, device: byId.get(deviceId) });
    } else if (attrs.first_point) {
      steps.push({ position: attrs.first_point.position || 0, device: byId.get(edge.src_device_id) });
    } else {
      steps.push({ position: attrs.position || 0, device: byId.get(edge.dst_device_id) });
    }
  }
  return steps.sort((a, b) => a.position - b.position).map((s) => s.device).filter(Boolean);
}

export function chainSteps(node, edges, devices) {
  const names = new Map(devices.map((d) => [d.id, d.name]));
  const steps = [];
  for (const edge of edges) {
    const attrs = edge.attributes || {};
    if (attrs.chain !== node.id || isUniverseSource(node, edge)) continue;
    if (node.kind === 'channel') {
      const deviceId = edge.src_device_id === node.id ? edge.dst_device_id : edge.src_device_id;
      steps.push({ position: attrs.position || 0, name: names.get(deviceId) });
    } else if (attrs.first_point) {
      steps.push({ position: attrs.first_point.position || 0, name: names.get(edge.src_device_id) });
    } else {
      steps.push({ position: attrs.position || 0, name: names.get(edge.dst_device_id) });
    }
  }
  return steps.sort((a, b) => a.position - b.position).map((s) => s.name || '?');
}

export const channelsOf = (devices, listId) =>
  devices
    .filter((d) => d.kind === 'channel' && d.attributes?.list_id === listId)
    .sort((a, b) => (a.attributes.channel_number || 0) - (b.attributes.channel_number || 0));

// The outputs of a channel's source device a channel can be wired from, one per SOCKET. A connector
// group is one port with a `channels` count (a DI with two XLR outs is `out-xlr` x 2), so a port
// with N channels gives N slots `{id: '<port>:<n>', port, socket, label}`; a single-socket port
// keeps its bare id. Any audio out counts (playback devices, jack outs), XLR ports first. Mirrors
// api graph/audio_native.source_outputs (the server draws the source cable from the slot
// sourcePorts gives, with `src_socket` for a multi-socket port).
export const sourceOutputs = (device) => {
  const isXlr = (p) => String(p.connector || '').toLowerCase().includes('xlr');
  const ports = (device?.ports || []).filter(
    (p) => p.direction === 'out' && (p.signal == null || p.signal === 'audio'),
  );
  // Array.sort is stable: XLR first, the rest keep port order
  ports.sort((a, b) => Number(!isXlr(a)) - Number(!isXlr(b)));
  return ports.flatMap((p) => {
    const count = Number(p.channels) || 1;
    const label = p.label || p.id;
    if (count <= 1) return [{ id: p.id, port: p.id, socket: null, label }];
    return Array.from({ length: count }, (_, i) => ({
      id: `${p.id}:${i + 1}`,
      port: p.id,
      socket: i + 1,
      label: `${label} ${i + 1}`,
    }));
  });
};

// How many channels of one list a device can feed: one per output socket (a stereo DI feeds two),
// and at least one, so a source without audio outputs can still be linked to a single channel.
export const sourceCapacity = (device) => Math.max(1, sourceOutputs(device).length);

// Which output of its source each channel of ONE list leaves from (channel id -> port id). Mirrors
// api graph/audio_native.assign_source_ports: a channel's own `source_port` wins when the device has
// that output, the rest take the next output nobody in the group has, in channel-number order (so a
// stereo pair gets out 1 / out 2), and when they run out the first output again (a split). Channels
// fed by a wireless receiver slot are left out, as their cable starts at the receiver.
export function sourcePorts(channels, devices) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const groups = new Map();
  for (const ch of channels) {
    const a = ch.attributes || {};
    if (byId.get(a.receiver_id)?.kind === 'wireless_receiver' && a.receiver_channel) continue;
    if (!a.source_device_id || !byId.has(a.source_device_id) || a.source_device_id === ch.id) continue;
    if (!groups.has(a.source_device_id)) groups.set(a.source_device_id, []);
    groups.get(a.source_device_id).push(ch);
  }
  const assigned = {};
  for (const [sourceId, members] of groups) {
    const outs = sourceOutputs(byId.get(sourceId)).map((p) => p.id);
    if (!outs.length) continue;
    members.sort(
      (x, y) =>
        (Number(x.attributes.channel_number) || 0) - (Number(y.attributes.channel_number) || 0) ||
        String(x.id).localeCompare(String(y.id)),
    );
    const taken = new Set();
    for (const ch of members) {
      if (outs.includes(ch.attributes.source_port)) {
        assigned[ch.id] = ch.attributes.source_port;
        taken.add(ch.attributes.source_port);
      }
    }
    for (const ch of members) {
      if (assigned[ch.id]) continue;
      const free = outs.find((o) => !taken.has(o)) ?? outs[0];
      assigned[ch.id] = free;
      taken.add(free);
    }
  }
  return assigned;
}

export const outputsOf = (devices, listId) =>
  devices
    .filter((d) => d.kind === 'output' && d.attributes?.list_id === listId)
    .sort((a, b) => a.position - b.position);

// Signals that run over a cable a stagebox can reach the mixer on: audio (analog or Dante/AES50/
// MADI over the network) and data (the ethernet switch fabric in between). Power, video, DMX and
// plot links are not part of the path a mic signal takes to the console.
const FEED_SIGNALS = new Set(['audio', 'data']);
export const isStagebox = (d) =>
  d.kind === 'digital_stagebox' ||
  d.kind === 'analog_stagebox' ||
  d.device_type === 'digital_stagebox' ||
  d.device_type === 'analog_stagebox';
export const isMixerDevice = (d) => d.kind === 'mixer' || d.device_type === 'mixer';

// Digital transports and the switched fabric they ride over that belong to the Dante / network
// patch surface (Phase E) — *not* the mixer soft patch. dSnake/Dante/AES50/AVB/MADI are the network
// transports; ethernet/ethercon are the point-to-point/network carriers. Kept in sync with the
// backend vocabulary in app/domains/audio/console.py (NETWORK_CONNECTORS) so a port labelled as a
// network connector on either side routes as a `data` edge.
export const NETWORK_CONNECTORS = new Set([
  'dsnake',
  'dante',
  'aes50',
  'avb',
  'madi',
  'ethernet',
  'ethercon',
]);

export const isNetworkConnector = (connector) =>
  !!connector && NETWORK_CONNECTORS.has(String(connector).toLowerCase());

// The device's ports that carry a Dante / network digital transport (transmitter/receiver capable).
// A 'both' connector group is stored as two ports (one in, one out) with the same connector, so
// this returns both the in and out sides.
export function networkPorts(device) {
  return (device?.ports || []).filter((p) => isNetworkConnector(p.connector));
}

// Every device carrying at least one Dante / network connector — the peer mesh of the Dante domain
// (Phase E). Unlike the console soft patch this is NOT mixer-anchored: a Dante stagebox, I/O rack,
// switch or laptop all appear, independently of whether a console is present, because Dante/AVB/MADI
// routing is a device-to-device network concern, not console input patching.
export function networkDevices(devices) {
  return (devices || []).filter((d) => networkPorts(d).length);
}

// The stageboxes that reach a mixer, directly or indirectly: a stagebox patched into the mixer (or
// one of its channels) with an audio cable, or through any chain of network gear (switches,
// routers, computers) in between. The walk is undirected over audio/data edges, never expands into
// virtual nodes (channels, buses) and never passes through another console, so a stagebox that
// feeds a different mixer is not claimed by this one.
export function feedingStageboxes(mixer, devices, edges) {
  if (!mixer) return [];
  const byId = new Map(devices.map((d) => [d.id, d]));
  const listId = mixer.sound_list_id;
  const start = new Set([mixer.id, ...channelsOf(devices, listId).map((c) => c.id)]);
  const seen = new Set(start);
  const queue = [...start];
  const found = new Map();
  while (queue.length) {
    const id = queue.shift();
    for (const e of edges) {
      if (!FEED_SIGNALS.has(e.signal)) continue;
      let next = null;
      if (e.src_device_id === id) next = e.dst_device_id;
      else if (e.dst_device_id === id) next = e.src_device_id;
      if (!next || seen.has(next)) continue;
      const dev = byId.get(next);
      if (!dev) continue;
      seen.add(next);
      if (isStagebox(dev)) {
        found.set(next, dev);
        continue; // a stagebox is an end of the walk: its own inputs are the stage side
      }
      if (isVirtual(dev) || isMixerDevice(dev)) continue;
      queue.push(next);
    }
  }
  return [...found.values()];
}

// The label a port shows in the signal flow: the port's own label when it has one, else its
// connector ("XLR out"), never the raw generated id ("out-xlr3") alone.
export function portLabelOf(device, portId, socket = null) {
  const port = (device?.ports || []).find((p) => p.id === portId);
  let label;
  if (port?.label) label = port.label;
  else if (port?.connector) label = `${port.connector.toUpperCase()} ${port.direction || ''}`.trim();
  else label = portId || '';
  return socket ? `${label} ${socket}` : label;
}

// A port with several channels is a row of physical sockets (XLR in 1 … XLR in 32). Each socket is
// an option valued `<portId>#<n>`; a single-channel port stays one option valued by its id. Used
// by the connect form, so a mic can be cabled to one specific input of a stagebox.
export function socketOptions(device, direction) {
  const options = [];
  for (const p of device?.ports || []) {
    if (p.direction !== direction) continue;
    const count = Number(p.channels) || 1;
    const conn = (p.connector || direction).toUpperCase();
    if (count <= 1) {
      options.push({ label: `${p.id}${p.connector ? ` (${p.connector})` : ''}`, value: p.id });
      continue;
    }
    for (let i = 1; i <= count; i += 1) {
      options.push({ label: `${conn} ${direction} ${i}`, value: `${p.id}#${i}` });
    }
  }
  return options;
}

// Splits a socket option value into its port id and socket number (null for a plain port).
export function splitSocket(value) {
  const text = String(value ?? '');
  const at = text.lastIndexOf('#');
  if (at < 0) return { port: text, socket: null };
  return { port: text.slice(0, at), socket: Number(text.slice(at + 1)) || null };
}

// The cables a node has outside its patch chain (drawn in the inspector, not the chain editor), one
// line per cable, read from the graph edges: the node's own port, the other device and its port.
function mixerForChannel(channel, devices) {
  const listId = channel?.kind === 'channel' ? channel.attributes?.list_id : null;
  return listId
    ? devices.find(
        (device) =>
          isMixerDevice(device) && String(device.sound_list_id) === String(listId),
      )
    : null;
}

// The derived wireless TX -> receiver RF hop is a feed edge, not a patch-chain step, so the chain
// EDITOR (ChainDialog) cannot show it as an editable step. Return a read-only line for its `direct`
// block instead; the flow DIAGRAM renders the same hop as a real device node via channelFlowTree.
export function shureReceiverHop(node, edges, devices) {
  if (!node || node.kind !== 'channel') return null;
  const byId = new Map(devices.map((d) => [d.id, d]));
  const edge = edges.find(
    (e) =>
      e.attributes?.wireless_tx &&
      String(e.attributes.channel_id) === String(node.id) &&
      FEED_SIGNALS.has(e.signal),
  );
  if (!edge) return null;
  const tx = byId.get(edge.src_device_id);
  const rx = byId.get(edge.dst_device_id);
  if (!tx || !rx) return null;
  const sourceEdge = edges.find(
    (e) =>
      e.attributes?.channel_source &&
      String(e.attributes.channel_id) === String(node.id),
  );
  const outPort = sourceEdge ? portLabelOf(rx, sourceEdge.src_port) : edge.dst_port;
  return `${tx.name} → ${rx.name} (${portLabelOf(rx, edge.dst_port)} / ${outPort}) → ${node.name}`;
}

export function directConnections(node, edges, devices) {
  if (!node) return [];
  const byId = new Map(devices.map((d) => [d.id, d]));
  const ownerMixer = mixerForChannel(node, devices);
  return edges
    .filter(
      (e) =>
        FEED_SIGNALS.has(e.signal) &&
        !e.attributes?.chain &&
        !(ownerMixer && e.src_device_id === node.id && e.dst_device_id === ownerMixer.id) &&
        (e.src_device_id === node.id || e.dst_device_id === node.id),
    )
    .map((e) => {
      const incoming = e.dst_device_id === node.id;
      const other = byId.get(incoming ? e.src_device_id : e.dst_device_id);
      const socket = e.attributes?.dst_socket || null;
      const nodePort = incoming ? portLabelOf(node, e.dst_port, socket) : portLabelOf(node, e.src_port);
      const otherPort = incoming
        ? portLabelOf(other, e.src_port)
        : portLabelOf(other, e.dst_port, socket);
      const otherName = other?.name || '?';
      const text = incoming
        ? `${otherName} ${otherPort} → ${node.name} ${nodePort}`
        : `${node.name} ${nodePort} → ${otherName} ${otherPort}`;
      return { id: e.id, incoming, other: otherName, text };
    });
}

// The Patch column: what the node is connected to, upstream feeds first, then its patch chain, then
// cables out. A node with inspector cables includes its own name so the chain reads through it.
export function patchSummary(node, edges, devices) {
  const direct = directConnections(node, edges, devices);
  const chain = chainSteps(node, edges, devices);
  if (node.kind === 'channel') {
    const byId = new Map(devices.map((d) => [d.id, d]));
    const sourceId = node.attributes?.source_device_id;
    const source = byId.get(sourceId)?.name || node.attributes?.device || '';
    const upstream = source
      ? [source]
      : direct.filter((connection) => connection.incoming).map((connection) => connection.other);
    const inputPath =
      upstream.length || chain.length ? [...upstream, ...chain, node.name].join(' → ') : '';
    const outputPaths = direct
      .filter((connection) => !connection.incoming)
      .map((connection) => `${node.name} → ${connection.other}`);
    return [inputPath, ...outputPaths].filter(Boolean).join(' / ');
  }
  if (!direct.length) return chain.join(' → ');
  const upstream = direct.filter((d) => d.incoming).map((d) => d.other);
  const downstream = direct.filter((d) => !d.incoming).map((d) => d.other);
  return [...upstream, node.name, ...chain, ...downstream].join(' → ');
}

// --- soft patch in the signal flow ---------------------------------------------------------------
// A channel's soft patch (`attributes.dsp_source` {device_id, port_id, socket}) is a projection of
// its chain (#263): the server stamps the socket onto the strip-side hop as `in_port` / `in_socket`
// and keeps that hop last (`console.stamp_soft_hop` / `pin_soft_patch_last`). The source
// (microphone) is at the other end, with any analog hops (snakes, splitters, patch panels) between.

// Index of the soft-patched hop among chain `steps` (the last one on that device), or -1.
function softStepIndex(channel, steps) {
  const ref = channel?.attributes?.dsp_source;
  if (!ref?.device_id || !steps?.length) return -1;
  for (let i = steps.length - 1; i >= 0; i -= 1) {
    if (String(steps[i].device_id) === String(ref.device_id)) return i;
  }
  return -1;
}

// What the soft-patched hop shows: socket number, the port's connector and the label "In 5 (XLR3)".
export function softPatchInfo(channel, devices) {
  const ref = channel?.attributes?.dsp_source;
  if (!ref?.device_id) return null;
  const device = (devices || []).find((d) => d.id === ref.device_id);
  const port = (device?.ports || []).find((p) => p.id === ref.port_id);
  const connector = (port?.connector || '').toUpperCase();
  const socket = ref.socket || 1;
  return {
    device_id: ref.device_id,
    device_name: device?.name || '',
    port_id: ref.port_id || '',
    socket,
    connector,
    label: `In ${socket}${connector ? ` (${connector})` : ''}`,
  };
}

// `steps` plus the soft-patched hop when the chain has none for that device (a stale graph read
// mid-repatch, or a job saved before the server kept the hop). The flow then never jumps from the
// source straight to the strip past the stagebox the channel is patched to. Display only: the chain
// editor edits the real points and the server owns the hop.
function withSoftHop(channel, steps, devices) {
  const info = softPatchInfo(channel, devices);
  if (!info || softStepIndex(channel, steps) >= 0) return steps;
  return [
    ...steps,
    {
      device_id: info.device_id,
      connector: info.connector.toLowerCase(),
      patch_label: `In ${info.socket}`,
      in_port: info.port_id,
      in_socket: info.socket,
      out_port: '',
      notes: '',
      parent_index: null,
    },
  ];
}

// The channel's selected source and explicit patch points define its input route. Other cables
// connected to the channel remain separate branches; a physical device does not imply port routing.
// A step's own port as the flow prints it: a known port id gets its label ("XLR in 3"), anything
// else (free text from an older chain) is shown as typed.
function stepPortLabel(device, portId, socket) {
  if (!portId) return '';
  if ((device?.ports || []).some((p) => p.id === portId)) return portLabelOf(device, portId, socket || null);
  return socket ? `${portId} ${socket}` : portId;
}

export function channelFlowTree(channel, edges, devices, sourceLabel, steps = []) {
  steps = withSoftHop(channel, steps, devices);
  const byId = new Map(devices.map((d) => [d.id, d]));
  const sourceId = channel.attributes?.source_device_id;
  const ownerMixer = mixerForChannel(channel, devices);
  const pointEdges = edges.filter((edge) => edge.attributes?.chain === channel.id);
  const orderedPointEdges = [...pointEdges].sort(
    (a, b) => (a.attributes?.position || 0) - (b.attributes?.position || 0),
  );
  const pointEdgeFor = (index) => {
    const point = steps[index];
    const nextId = steps[index + 1]?.device_id || channel.id;
    const edgeAtPosition = orderedPointEdges[index];
    if (
      edgeAtPosition?.src_device_id === point.device_id &&
      edgeAtPosition?.dst_device_id === nextId
    ) {
      return edgeAtPosition;
    }
    return pointEdges.find(
      (edge) => edge.src_device_id === point.device_id && edge.dst_device_id === nextId,
    );
  };
  const sourceEdge = edges.find(
    (edge) =>
      edge.signal === 'audio' &&
      ((edge.attributes?.channel_source &&
        String(edge.attributes.channel_id) === String(channel.id)) ||
        (sourceId &&
          edge.src_device_id === sourceId &&
          [steps[0]?.device_id, channel.id].includes(edge.dst_device_id))),
  ) || edges.find(
    (edge) =>
      steps.length > 0 &&
      // the console's own link to a stagebox (dSNAKE / Dante / ethernet) carries the stagebox's
      // return, it is not where this channel's signal comes from
      edge.src_device_id !== ownerMixer?.id &&
      FEED_SIGNALS.has(edge.signal) &&
      edge.dst_device_id === steps[0].device_id &&
      !edge.attributes?.chain &&
      byId.has(edge.src_device_id) &&
      !steps.some((step) => step.device_id === edge.src_device_id),
  );
  // A Shure RF hop (issue #198, phase 5) is a real derived audio edge from the wireless
  // transmitter into receiver.rf{slot}. The receiver must appear BETWEEN that transmitter and
  // the wired Receiver -> Stagebox -> Mixer chain. Keep the chain's own sourceEdge for port
  // labels; only the ROOT source becomes the transmitter, and the receiver is wrapped in as
  // an extra device hop. Channels without the hop behave exactly as before.
  const wirelessEdge = edges.find(
    (edge) =>
      edge.attributes?.wireless_tx &&
      String(edge.attributes.channel_id) === String(channel.id) &&
      FEED_SIGNALS.has(edge.signal),
  );
  const channelSourceEdge = edges.find(
    (edge) =>
      edge.attributes?.channel_source &&
      String(edge.attributes.channel_id) === String(channel.id),
  );
  const receiverDevice = wirelessEdge ? byId.get(wirelessEdge.dst_device_id) : null;
  // The source is the linked gear, else a feeding device found by the edges, else - for a mic that
  // is only named in the Source device field (no gear linked) - a label-only source, so the flow
  // always starts at the microphone the patch summary names.
  const typedSource = String(channel.attributes?.device || '').trim();
  const sourceDevice =
    (wirelessEdge ? byId.get(wirelessEdge.src_device_id) : null) ||
    byId.get(sourceId) ||
    byId.get(sourceEdge?.src_device_id) ||
    (typedSource ? { id: `source-text-${channel.id}`, name: typedSource } : null);
  const incomingEdges = edges.filter(
    (edge) =>
      FEED_SIGNALS.has(edge.signal) &&
      edge.dst_device_id === channel.id &&
      !edge.attributes?.chain &&
      byId.has(edge.src_device_id),
  );
  const directFeeds =
    steps.length || sourceDevice
      ? []
      : incomingEdges.map((edge) => ({ edge, device: byId.get(edge.src_device_id) }));
  const soft = softPatchInfo(channel, devices);
  const softIndex = softStepIndex(channel, steps);
  // The end of the flow is the mixer strip: "Console · Ch 5 Vox". When the last hop is the
  // soft-patched device, the link from it to the strip is the console's own transport (dSnake,
  // Dante), not a cable: it gets no label or connector. The "In 5" and the XLR belong to the cable
  // *into* the stagebox and to its box ("XLR3 in 5"), where they are already shown. Only a strip fed
  // straight by an analog cable keeps that cable's connector on the last link.
  const stripName = sourceLabel || channel.name;
  // The strip always carries its number so the flow reads the same with or without a console
  // device in the job: "Ch 1 Vox", or "Console · Ch 1 Vox" when the list has its console.
  const channelNumber = channel.attributes?.channel_number;
  const numbered = String(stripName || '').replace(/\s+/g, ' ').trim();
  const withNumber =
    channelNumber == null || new RegExp(`^ch\\s*${channelNumber}\\b`, 'i').test(numbered)
      ? numbered
      : `Ch ${channelNumber} ${numbered}`.trim();
  const stripLabel = ownerMixer ? `${ownerMixer.name} · ${withNumber}` : withNumber;
  const endpoint = (id, edge = null) => ({
    id,
    device_id: channel.id,
    label: stripLabel,
    kind: 'channel',
    // after a soft-patched box the strip is reached over the console's own transport, not a cable
    transport: !!(soft && softIndex === steps.length - 1 && steps.length),
    in_port: edge
      ? portLabelOf(channel, edge.dst_port, edge.attributes?.dst_socket || null)
      : '',
    out_port: '',
    connector: soft && softIndex === steps.length - 1 ? '' : steps.at(-1)?.connector || channel.attributes?.input_type || '',
    patch_label: '',
    children: [],
  });
  const routes = [];
  if (steps.length || sourceDevice) {
    const finalEdge = steps.length ? pointEdgeFor(steps.length - 1) : sourceEdge;
    let route = endpoint(`channel-${channel.id}`, finalEdge);
    for (let index = steps.length - 1; index >= 0; index -= 1) {
      const step = steps[index];
      const device = byId.get(step.device_id);
      const incoming = index === 0 ? sourceEdge : pointEdgeFor(index - 1);
      const outgoing = pointEdgeFor(index);
      route = {
        id: `channel-step-${channel.id}-${index}`,
        device_id: step.device_id || null,
        label: device?.name || '?',
        kind: 'device',
        // both ends of every hop name the exact socket (#263): the edge's socket, else the step's
        // own chosen port and socket (a hop whose edge the graph has not caught up with yet)
        in_port:
          incoming?.dst_device_id === device?.id
            ? portLabelOf(device, incoming.dst_port, incoming.attributes?.dst_socket || null)
            : stepPortLabel(device, step.in_port, step.in_socket),
        out_port:
          outgoing?.src_device_id === device?.id
            ? portLabelOf(device, outgoing.src_port, outgoing.attributes?.src_socket || null)
            : stepPortLabel(device, step.out_port, step.out_socket),
        connector: step.connector || '',
        patch_label: step.patch_label || '',
        // the soft-patched hop shows the real input socket it is plugged into: "XLR3 in 5"
        ...(soft && index === softIndex
          ? {
              soft_patch: {
                connector: soft.connector || (step.connector || '').toUpperCase(),
                socket: soft.socket,
              },
            }
          : {}),
        children: [route],
      };
      // the cable to the next box leaves by this box's out (both ends are named on the link)
      route.children[0].from_port = route.out_port;
    }
    routes.push(route);
  } else {
    routes.push(
      ...directFeeds.map(({ edge, device }, index) => ({
        id: `channel-feed-${edge.id}`,
        device_id: device.id,
        label: device.name,
        kind: 'source',
        in_port: '',
        out_port: portLabelOf(device, edge.src_port),
        connector: '',
        children: [
          { ...endpoint(`channel-${channel.id}-feed-${index}`, edge), from_port: portLabelOf(device, edge.src_port) },
        ],
      })),
    );
  }
  // Decorate EVERY channel-input route with the Shure receiver hop and the source node. This runs
  // AFTER both branches, so a bound wireless channel shows its receiver even when it has no patch
  // steps (the directFeeds branch) -- previously the wrapper only lived inside the `if` branch.
  let sourceOutPort = '';
  if (wirelessEdge && sourceDevice && wirelessEdge.src_device_id === sourceDevice.id) {
    sourceOutPort = portLabelOf(sourceDevice, wirelessEdge.src_port, wirelessEdge.attributes?.src_socket || null);
  } else if (sourceEdge && sourceDevice && sourceEdge.src_device_id === sourceDevice.id) {
    sourceOutPort = portLabelOf(sourceDevice, sourceEdge.src_port, sourceEdge.attributes?.src_socket || null);
  }
  const firstHopId = wirelessEdge ? wirelessEdge.dst_device_id : steps[0]?.device_id;
  const decorate = (r) => {
    let out = r;
    if (wirelessEdge && receiverDevice) {
      out = {
        id: `channel-receiver-${channel.id}`,
        device_id: receiverDevice.id,
        label: receiverDevice.name,
        kind: 'device',
        in_port: portLabelOf(receiverDevice, wirelessEdge.dst_port),
        out_port: channelSourceEdge
          ? portLabelOf(receiverDevice, channelSourceEdge.src_port)
          : '',
        connector: '',
        patch_label: '',
        children: [{ ...out, from_port: channelSourceEdge ? portLabelOf(receiverDevice, channelSourceEdge.src_port) : '' }],
      };
    }
    if (sourceDevice && sourceDevice.id !== firstHopId) {
      out = {
        id: `channel-source-${channel.id}`,
        device_id: sourceDevice.id,
        label: sourceDevice.name,
        kind: 'source',
        in_port: '',
        out_port: sourceOutPort,
        connector: '',
        children: [{ ...out, from_port: sourceOutPort }],
      };
    }
    return out;
  };
  for (let i = 0; i < routes.length; i += 1) routes[i] = decorate(routes[i]);
  for (const edge of edges.filter(
    (item) =>
      FEED_SIGNALS.has(item.signal) &&
      item.src_device_id === channel.id &&
      item.dst_device_id !== ownerMixer?.id &&
      !item.attributes?.chain &&
      byId.has(item.dst_device_id),
  )) {
    const destination = byId.get(edge.dst_device_id);
    routes.push({
      id: `channel-output-${edge.id}`,
      device_id: channel.id,
      label: sourceLabel || channel.name,
      kind: 'channel',
      in_port: '',
      out_port: portLabelOf(channel, edge.src_port),
      connector: '',
      children: [
        {
          id: `channel-output-device-${edge.id}`,
          from_port: portLabelOf(channel, edge.src_port),
          device_id: destination.id,
          label: destination.name,
          kind: 'device',
          in_port: portLabelOf(destination, edge.dst_port, edge.attributes?.dst_socket || null),
          out_port: '',
          connector: edge.attributes?.connector || '',
          patch_label: edge.attributes?.patch_label || '',
          children: [],
        },
      ],
    });
  }
  return routes.length ? routes : [endpoint(`channel-${channel.id}`)];
}

// Return only the channel routes that actually contain a device. A gear node may be used by
// several channels, so each matching channel keeps its own diagram instead of joining nearby
// graph edges into an implied signal path.
export function channelFlowsForDevice(deviceId, devices, edges) {
  if (!deviceId) return [];
  return devices
    .filter((device) => device.kind === 'channel')
    .flatMap((channel) => {
      const routes = channelFlowTree(
        channel,
        edges,
        devices,
        channel.name,
        chainForm(channel, edges, devices),
      );
      const containsDevice = (nodes) =>
        nodes.some(
          (node) =>
            node.device_id === deviceId ||
            containsDevice(node.children || []),
        );
      return containsDevice(routes) ? [{ channel, routes }] : [];
    });
}

export const videoListsOf = (devices) =>
  devices.filter((d) => d.kind === 'video_list').sort((a, b) => a.position - b.position);

export const videoRowsOf = (devices, listId, kind) =>
  devices
    .filter((d) => d.kind === kind && d.attributes?.list_id === listId)
    .sort((a, b) => a.position - b.position);

// Every point of a video chain with the data the chain dialog edits, in order. Input chains have
// one edge per point; output chains keep the points that start a branch on the destination node.
export function videoChainForm(node, edges, devices) {
  let points = [];
  if (Array.isArray(node.attributes?.points)) {
    // the chain's own points are the source of truth (issue #263), sockets included
    points = node.attributes.points.map((p) => ({ ...p }));
  } else {
    for (const edge of edges) {
      const attrs = edge.attributes || {};
      if (attrs.chain !== node.id || !attrs.point_id) continue;
      points.push({ ...attrs, device_id: edge.dst_device_id });
    }
    for (const root of node.attributes?.roots || []) points.push(root);
  }
  points.sort((a, b) => (a.position || 0) - (b.position || 0));
  const index = new Map(points.map((p, i) => [p.point_id, i]));
  return points
    .filter((p) => devices.some((d) => d.id === p.device_id))
    .map((p) => ({
      device_id: p.device_id,
      connector: p.connector || '',
      patch_label: p.patch_label || '',
      source_port: p.source_port || '',
      source_socket: p.source_socket || null,
      input_port: p.input_port || '',
      input_socket: p.input_socket || null,
      notes: p.notes || '',
      parent_index: p.parent_id && index.has(p.parent_id) ? index.get(p.parent_id) : null,
    }));
}

export const videoChainNames = (node, edges, devices) =>
  videoChainForm(node, edges, devices).map(
    (step) => devices.find((d) => d.id === step.device_id)?.name || '?',
  );

// The device nodes of a video chain, in order (same use as chainDevices).
export const videoChainDevices = (node, edges, devices) =>
  videoChainForm(node, edges, devices)
    .map((step) => devices.find((d) => d.id === step.device_id))
    .filter(Boolean);

export const nextChannelNumber = (channels) =>
  channels.reduce((max, c) => Math.max(max, c.attributes?.channel_number || 0), 0) + 1;

// Steps the chain dialog edits, rebuilt from the graph so saving sends the whole chain. A channel's
// or bus's own points are read when the node has them (they are the source of truth and carry the
// exact sockets, issue #263; the edges the sync draws do not), else the chain's edges.
export function chainForm(node, edges, devices) {
  if (['channel', 'output'].includes(node?.kind) && Array.isArray(node.attributes?.points)) {
    const points = [...node.attributes.points].sort((a, b) => (a.position || 0) - (b.position || 0));
    const index = new Map(points.map((p, i) => [p.point_id, i]));
    return points
      .filter((p) => devices.some((d) => d.id === p.device_id))
      .map((p) => ({
        device_id: p.device_id,
        connector: p.connector || '',
        patch_label: p.patch_label || '',
        ...(node.kind === 'output' ? { bus_connector: p.bus_connector || '' } : {}),
        in_port: p.in_port || '',
        in_socket: p.in_socket || null,
        out_port: p.out_port || '',
        out_socket: p.out_socket || null,
        notes: p.notes || '',
        parent_index: p.parent_id && index.has(p.parent_id) ? index.get(p.parent_id) : null,
      }));
  }
  const byPos = [];
  for (const edge of edges) {
    const attrs = edge.attributes || {};
    if (attrs.chain !== node.id || isUniverseSource(node, edge)) continue;
    const point = attrs.first_point || attrs;
    byPos.push({
      position: point.position || 0,
      device_id:
        node.kind === 'channel'
          ? edge.src_device_id === node.id
            ? edge.dst_device_id
            : edge.src_device_id
          : attrs.first_point
            ? edge.src_device_id
            : edge.dst_device_id,
      connector: point.connector || '',
      patch_label: point.patch_label || '',
      bus_connector: point.bus_connector || '',
      in_port: point.in_port || '',
      out_port: point.out_port || '',
      notes: point.notes || '',
      point_id: point.point_id || point.step_id,
      parent_id: point.parent_id || null,
    });
  }
  byPos.sort((a, b) => a.position - b.position);
  const index = new Map(byPos.map((p, i) => [p.point_id, i]));
  return byPos
    .filter((p) => devices.some((d) => d.id === p.device_id))
    .map((p) => ({
      device_id: p.device_id,
      connector: p.connector,
      patch_label: p.patch_label,
      in_port: p.in_port,
      out_port: p.out_port,
      notes: p.notes,
      parent_index: p.parent_id && index.has(p.parent_id) ? index.get(p.parent_id) : null,
    }));
}

export const DEVICE_TYPES = [
  'digital_stagebox',
  'analog_stagebox',
  'mixer',
  'split',
  'network',
  'direct',
  'switcher',
  'router',
  'multiviewer',
  'camera',
  'lens',
  'ptz_camera',
  'computer',
  'patchbay',
  'converter',
  'encoder',
  'recorder',
  'screen',
  'projector',
  'fixture',
  'wireless_receiver',
  'other',
];

export const IO_DEVICE_TYPES = ['mixer', 'switcher', 'router', 'multiviewer'];
export const CAMERA_TYPES = ['camera', 'ptz_camera'];

// Audio gear that is actively powered (needs a mains inlet) versus passive source gear
// (microphones, mic stands, DIs, instruments). Passive gear defaults to no power inlet.
export const POWERED_AUDIO_TYPES = new Set([
  'mixer',
  'switcher',
  'router',
  'multiviewer',
  'digital_stagebox',
  'analog_stagebox',
  'split',
  'patchbay',
  'converter',
  'encoder',
  'network',
  'computer',
  'recorder',
  'wireless_receiver',
]);

export function signalForType(type) {
  if (type === 'fixture') return 'dmx';
  if (['camera', 'ptz_camera', 'lens', 'screen', 'projector', 'switcher', 'multiviewer'].includes(type)) {
    return 'video';
  }
  return 'audio';
}

const slug = (connector) => String(connector || '').toLowerCase() || 'x';

// A connector group is what the editor shows for a device's connectors: a direction ('in', 'out'
// or 'both'), a connector type and how many of them. The graph has no bidirectional port, so a
// 'both' group is stored as two ports (one in, one out) with the same connector and count, and
// shown as one group again when a matching in/out pair is found.
export const CONNECTOR_CHOICES = [
  { value: 'xlr3', label: 'XLR 3-pin' },
  { value: 'xlr5', label: 'XLR 5-pin' },
  { value: 'trs', label: 'TRS / jack' },
  { value: 'speakon', label: 'Speakon' },
  { value: 'dante', label: 'Dante' },
  { value: 'dsnake', label: 'dSnake' },
  { value: 'aes50', label: 'AES50' },
  { value: 'madi', label: 'MADI' },
  { value: 'avb', label: 'AVB' },
  { value: 'ethernet', label: 'Ethernet (RJ45)' },
  { value: 'ethercon', label: 'etherCON' },
  { value: 'fiber', label: 'Fibre' },
  { value: 'sdi', label: 'SDI' },
  { value: 'hdmi', label: 'HDMI' },
  { value: 'displayport', label: 'DisplayPort' },
  // Video transports the FreeShow-bridge templates use (issue #195). `displayport`/`fiber` are
  // physical/alt-mode links; NDI, USB-C and SRT are the ones a template port actually names.
  { value: 'ndi', label: 'NDI' },
  { value: 'usb-c', label: 'USB-C' },
  { value: 'srt', label: 'SRT' },
  { value: 'bnc', label: 'BNC' },
  { value: 'usb', label: 'USB' },
  { value: 'dmx', label: 'DMX (XLR 5)' },
  { value: 'powercon', label: 'powerCON' },
  { value: 'schuko', label: 'Schuko' },
  { value: 'cee16', label: 'CEE 16 A' },
];

// One-tap additions for the connector editor. Adding one that already exists adds to its count.
// The digital transports (Dante/dSnake/AES50/AVB/MADI) and the switched fabric (Ethernet) carry
// audio *over* the network, so their link signal is `data` (not `audio`): that is what lets Phase E
// route Dante/network flows as `data` edges and still be treated as a feed signal by the stagebox
// walk. Adding `signal` here means a device built from a preset gets the right port signal without a
// manual step.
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
        // Two video ports can share a connector/count but differ in protocol, role or FreeShow
        // target. Folding them into one 'both' group would keep only one port's metadata, so the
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
// Spreading `...g` on every branch is what keeps the video-only port fields (protocol, role,
// FreeShow target, ...) alive through the round-trip: a 'both' group simply gives both halves the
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

// The FreeShow endpoint editor owns exactly three fields (issue #195). Normalise them into the
// `attributes.freeshow` shape, and return null when none is filled: an untouched form must not
// write an empty binding over a device that never had one, or Link would see a spurious planned
// endpoint for every video device that gets edited.
export function freeshowBinding(form) {
  const raw = form?.freeshow || {};
  const binding = {
    output_id: String(raw.output_id ?? '').trim(),
    stage_layout: String(raw.stage_layout ?? '').trim(),
    show_name: String(raw.show_name ?? '').trim(),
  };
  return Object.values(binding).some(Boolean) ? binding : null;
}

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
  // The binding is surfaced either as the read payload's top-level `freeshow` or as the raw
  // `attributes.freeshow`. Always seed a writable object with the three editable keys so the
  // DeviceDialog q-inputs have a target even on a device with no binding.
  const binding = node?.freeshow || attrs.freeshow || {};
  const form = {
    name: node?.name || '',
    device_type: node?.kind || 'other',
    notes: node?.notes || '',
    ports: portGroups(node?.ports).map((g) => ({ ...g })),
    freeshow: {
      output_id: binding.output_id || '',
      stage_layout: binding.stage_layout || '',
      show_name: binding.show_name || '',
    },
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
  // Merge the FreeShow binding into the attributes we emit (the server keeps every other key via
  // mirror.merged_attributes, so this neither replaces nor drops unknown attributes). A device
  // that had a binding but whose form is now empty gets `null` to clear it; one that never had a
  // binding and still has an empty form emits no `freeshow` key at all.
  const freeshow = freeshowBinding(form);
  const hadFreeshow = Boolean(node?.freeshow || node?.attributes?.freeshow);
  if (freeshow || hadFreeshow) attributes.freeshow = freeshow;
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
  // The FreeShow binding travels in `attributes` (mirroring devicePatch). The legacy audio-devices
  // endpoint ignores unknown keys, but the same shape is what the graph create/batch routes accept,
  // so a binding typed on a new device is never silently missing from the body.
  const freeshow = freeshowBinding(form);
  if (freeshow) body.attributes = { ...(body.attributes || {}), freeshow };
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

// --- the two ends of a cable in a flow diagram ------------------------------------------------
// One end, short enough for the gap between two boxes: "Out 9" / "In 2" when the port has a socket
// number, else the port's own name ("XLR3 out" on a mic). Empty when not known.
function socketEnd(word, label) {
  const text = String(label || '').trim();
  if (!text) return '';
  const number = text.match(/(\d+)$/);
  return number ? `${word} ${number[1]}` : text;
}
// A box listing several outputs ("Out 9, Out 11") cannot say which one a child's cable uses, so
// only a single output is a fallback when the child does not name its own (`from_port`).
export const singleOut = (out) => (out && !String(out).includes(',') ? out : '');
// "Out 9 → In 2": the output the cable leaves its parent by and the input it enters the child at
// (a soft-patched child's socket), "?" for an end that is not known, '' when neither is.
// The text under a cable's arrow: its connector and its patch label, except a label that is only a
// generated socket name ("In 2", "Out 9-10", "Out 9, Out 11"). The ends above the line already say
// where the cable goes, and an older generated label left behind after a socket change would
// contradict them ("Out 9 → In 1" over "In 2"). Typed text ("Kick split") is kept.
export function cableNote(child, withEnds) {
  const label = String(child?.patch_label || '').trim();
  const generated = /^((in|out)\s*\d+([-–]\d+)?)(\s*,\s*(in|out)\s*\d+([-–]\d+)?)*$/i.test(label);
  return [withEnds && generated ? '' : label, child?.connector].filter(Boolean).join(' · ');
}
export function cableEnds(fromPort, child) {
  const into = child?.soft_patch ? `${child.soft_patch.socket}` : child?.in_port;
  const ends = [socketEnd('Out', fromPort), socketEnd('In', into)];
  if (!ends[0] && !ends[1]) return '';
  return `${ends[0] || '?'} → ${ends[1] || '?'}`;
}

// Device ids a bus is soft-patched out to (the refs of its out_endpoints). Those hops are owned by
// the Soft patch tab, so the chain editor locks them and the flow shows them as outputs of the bus.
export function busSoftPatchDeviceIds(bus) {
  const ids = new Set();
  // The console summary exposes out_endpoints at the top level; the graph node keeps them in
  // attributes. Accept both so the helper works whichever object the caller has.
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  for (const ep of endpoints) {
    for (const ref of ep.refs || []) {
      if (ref.device_id != null) ids.add(String(ref.device_id));
    }
  }
  return ids;
}

// The signal-flow tree of a bus. The bus is always the source; nothing "feeds into" it. Everything
// else is an output: soft-patched outputs (out_endpoints) hang straight off the bus in parallel, and
// any device the user added further down the chain comes last, following the output it branches from.
// A console root hop (the list's mixer, dropped in the editor too) is removed — console and bus are
// one strip. Manual hops stored at position 0 are NOT a feed: they sort after the soft-patch outputs.
export function busFlowTree(bus, steps, devices, edges, isMixer = () => false) {
  const hasRootHop = edges.some((e) => e.attributes?.chain === bus.id && e.attributes?.first_point);
  const rootDevice = hasRootHop && steps.length
    ? devices.find((d) => d.id === steps[0].device_id)
    : null;
  const softIds = busSoftPatchDeviceIds(bus);
  // Drop a console root only when it is NOT itself the soft-patch output. When a bus is patched to
  // the console's own sockets (e.g. Out 2 -> GLD-80 ports 3-4), the backend stores just that one
  // mixer root point and it is the output — dropping it would hide the patch from the flow.
  const dropRoot = !!(rootDevice && isMixer(rootDevice) && !softIds.has(String(rootDevice.id)));

  const base = (dropRoot ? steps.slice(1) : steps).map((s) => ({ ...s }));
  if (dropRoot) {
    for (const s of base) {
      s.parent_index = s.parent_index == null || s.parent_index === 0 ? null : s.parent_index - 1;
    }
  }
  // Partition into soft-patch outputs and manual steps. Soft outputs are parallel children of the
  // bus (parent null). Manual steps come last: one patched forward from an output follows that output,
  // and a manual hop stored at position 0 (which soft-patch outputs hang off in the stored chain) is
  // chained after the last output rather than shown as a feed into the bus.
  // A device the bus leaves by is ONE box, however many endpoints (or stored hops) use it: AR2412
  // with Out 9-10 and Out 11-12 is one AR2412, not two. The other hops on that device are folded
  // into the first, and a manual step patched from one of them follows the merged box.
  const firstOn = new Map();
  const soft = [];
  for (const s of base.filter((x) => softIds.has(String(x.device_id)))) {
    const key = String(s.device_id);
    if (firstOn.has(key)) continue;
    firstOn.set(key, s);
    soft.push(s);
  }
  const mergedInto = new Map(
    base.filter((s) => softIds.has(String(s.device_id))).map((s) => [s, firstOn.get(String(s.device_id))]),
  );
  const manual = base.filter((s) => !softIds.has(String(s.device_id)));
  const ordered = [...soft, ...manual];
  const newIndex = new Map(ordered.map((s, i) => [s, i]));
  for (const [s, into] of mergedInto) newIndex.set(s, newIndex.get(into));
  const softIndices = soft.map((s) => newIndex.get(s));
  const lastSoftIndex = softIndices.length ? softIndices[softIndices.length - 1] : null;
  // Manual hops with no explicit "Från steg" follow the soft outputs one-to-one: the first follows
  // the first output, the second the second, and so on. Using the single lastSoftIndex for all of
  // them stacked every device onto the last output (e.g. two speakers both under "Out 2"). When
  // there are more hops than outputs, the extras repeat from the first output.
  let autoParent = 0;
  for (const s of ordered) {
    if (softIds.has(String(s.device_id))) {
      s.parent_index = null;
      // The sockets the bus leaves by are this box's outputs ("Out 9–10, Out 11–12"), printed on
      // the box. The link from the bus to it is the console's own transport (a dSnake, Dante), not
      // a cable, so it carries no label or connector, the same as a channel's soft patch.
      s.out_label = busDeviceOutLabel(bus, s.device_id) || '';
      s.patch_label = '';
      s.connector = '';
      s.transport = true;
      continue;
    }
    const oldParent = s.parent_index == null ? null : base[s.parent_index];
    // the hop it really hangs off names the out socket of the cable, even after that hop was
    // merged into one box with the device's other outputs
    if (oldParent?.out_port) {
      s.from_label = stepPortLabel(
        devices.find((d) => d.id === oldParent.device_id),
        oldParent.out_port,
        sideSocket(bus, oldParent, s.bus_connector),
      );
    }
    if (oldParent && newIndex.has(oldParent)) {
      s.parent_index = newIndex.get(oldParent);
    } else if (softIndices.length) {
      s.parent_index = softIndices[autoParent % softIndices.length];
      autoParent += 1;
    } else {
      s.parent_index = lastSoftIndex; // null when the bus has no soft outputs
    }
  }
  const tree = flowTree(bus.name, ordered, devices, { separateRoots: true });
  // Make the source node read "Bus" rather than the generic "Source".
  if (tree.length && tree[0].kind === 'source') tree[0].kind = 'bus';
  return tree;
}

// A readable label for the sockets a bus is soft-patched out to, e.g. "Out 3–4 / Out 2 (L)". Used on
// the locked hop in the chain editor, where the stored point itself has no patch_label.
export function busPatchLabel(bus) {
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const labels = endpoints.map((e) => {
    const run = socketRunText((e.refs || []).map((r) => r.socket));
    const side = e.side ? ` (${String(e.side).toUpperCase()})` : '';
    return run ? `Out ${run}${side}` : '';
  }).filter(Boolean);
  return [...new Set(labels)].join(' · ');
}

// The output socket a step's cable really leaves a stereo / LCR hop by. A soft-patched hop stores
// only its endpoint's first socket (the L of "Out 9-10"), and the step it feeds says which part of
// the bus it takes (`bus_connector` L / C / R). R of the 9-10 pair is Out 10, not Out 9. Without a
// side, or off an endpoint, the hop's own socket.
function sideSocket(bus, hop, side) {
  const own = Number(hop?.out_socket) || 1;
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const endpoint = endpoints.find((e) =>
    (e.refs || []).some(
      (r) => String(r.device_id) === String(hop?.device_id) && r.port_id === hop?.out_port && Number(r.socket) === own,
    ),
  );
  const refs = endpoint?.refs || [];
  const at = side ? (SIDES[refs.length] || []).indexOf(String(side).toUpperCase()) : -1;
  return at >= 0 && refs[at] ? Number(refs[at].socket) : own;
}

// The sockets a bus leaves one device by, each endpoint's run once: "Out 9–10, Out 11–12" or
// "Out 2 (L)". Empty when no endpoint uses the device.
export function busDeviceOutLabel(bus, deviceId) {
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const labels = endpoints
    .map((e) => {
      const here = (e.refs || []).filter((r) => String(r.device_id) === String(deviceId));
      const run = socketRunText(here.map((r) => r.socket));
      const side = e.side ? ` (${String(e.side).toUpperCase()})` : '';
      return run ? `Out ${run}${side}` : '';
    })
    .filter(Boolean);
  return [...new Set(labels)].join(', ');
}

// Steps for a bus's Edit-patch dialog. Soft-patched output hops (out_endpoints) are flagged
// `softPatched` for a badge, but are ordinary editable steps (issue #263: their Out socket is the
// bus endpoint, editable here or in the Soft patch tab; the server keeps both in step). Other hops
// (a manual device such as a speaker further down the chain, or a manual hop stored at position 0)
// are listed as they are. Only a console root hop — the list's mixer feeding the bus, which is not itself a
// soft-patch output — is hidden, because the bus is the source. Steps keep their position and
// parent_index untouched: cleaned() saves every step back, so reindexing here would rewire the bus.
export function busChainEditorSteps(bus, steps, edges, devices = [], isMixer = () => false) {
  const hasRootHop = edges.some((e) => e.attributes?.chain === bus.id && e.attributes?.first_point);
  const softIds = busSoftPatchDeviceIds(bus);
  const rootDevice = hasRootHop && steps.length
    ? devices.find((d) => d.id === steps[0].device_id)
    : null;
  const claimed = new Set();
  return steps.map((s, i) => {
    // Only hide a console/mixer root hop (console and bus are one strip). A manual hop at position 0
    // (e.g. a speaker) is a real chain step and stays visible.
    const isConsoleRoot = !!(rootDevice && i === 0 && isMixer(rootDevice) && !softIds.has(String(s.device_id)));
    // A soft-patched hop's sockets live in out_endpoints, not in the stored point's patch_label. Give
    // the locked row a readable "Out 3–4" label so the editor shows which ports the bus leaves from.
    const patchLabel = softIds.has(String(s.device_id)) && !s.patch_label
      ? busPatchLabel(bus) || s.patch_label
      : s.patch_label;
    // A soft-patched step stands for one bus endpoint and shows it whole: its first socket and
    // width (`out_span`, 2 for a stereo pair, 3 for LCR, 1 for one side). The editor picks the pair
    // as one choice, and `endpoint_id` makes the save move the soft patch with it (server:
    // `patching.move_endpoints_to_hops`). A hop with no socket stored (saved before #263, or added
    // by the user on that device) takes the first endpoint on its device that no other step has.
    const endpoint = softIds.has(String(s.device_id)) ? endpointForStep(bus, s, claimed) : null;
    if (endpoint) claimed.add(endpoint);
    const first = endpoint?.refs?.[0];
    return {
      ...s,
      ...(first ? { out_port: first.port_id, out_socket: Number(first.socket) || 1 } : {}),
      ...(endpoint
        ? {
            endpoint_id: endpoint.id || null,
            out_span: endpoint.side ? 1 : (endpoint.refs || []).length || 1,
            // the endpoint's own sockets, so the editor can show "L 9, R 10" and pick one side
            endpoint_sockets: (endpoint.refs || []).map((r) => Number(r.socket) || 1),
          }
        : {}),
      patch_label: patchLabel,
      hidden: isConsoleRoot,
      softPatched: softIds.has(String(s.device_id)),
    };
  });
}

// The endpoint a soft-patched bus step stands for: the one holding the step's out socket (any of
// its sockets, so a hop on the R of a pair still finds the pair), else the first endpoint on the
// step's device that no earlier step took (`claimed`).
function endpointForStep(bus, step, claimed) {
  const endpoints = (bus?.out_endpoints || bus?.attributes?.out_endpoints || []).filter((e) =>
    (e.refs || []).some((r) => String(r.device_id) === String(step.device_id) && r.port_id),
  );
  const holding = step.out_port
    ? endpoints.find((e) =>
        (e.refs || []).some((r) => r.port_id === step.out_port && Number(r.socket) === Number(step.out_socket || 1)),
      )
    : null;
  return holding || endpoints.find((e) => !claimed.has(e)) || null;
}

export const powerInletLabel = (inlet) =>
  POWER_INLETS.find((i) => i.value === (inlet || 'iec_c13'))?.label || inlet;

// The lead a device needs to reach a node outlet: a detachable inlet (IEC C13 unless stated) needs
// a cable to the outlet's connector, a fixed Schuko cable only fits a Schuko outlet. Same wording as
// the power sheet (api/app/domains/reports/power_context.py).
export function cableFor(inlet, outletLabel) {
  const kind = inlet || 'iec_c13';
  if (kind === 'none') return '';
  if (kind === 'iec_c13') return `IEC C13 → ${outletLabel}`;
  if (kind === 'attached_schuko') return /schuko/i.test(outletLabel) || !outletLabel ? 'Fixed cable (Schuko)' : `Fixed Schuko → ${outletLabel}`;
  return `${powerInletLabel(kind)} → ${outletLabel}`;
}

// Output (bus) modes and the channels a bus has: a connection on the bus is for one of them
// (OutputPatchPoint.bus_connector). A mono bus has none. Names can also be typed in.
export const OUTPUT_MODES = [
  { value: 'mono', channels: [] },
  { value: 'stereo', channels: ['L', 'R'] },
  { value: 'stereo_sub', channels: ['L', 'R', 'Sub'] },
  { value: 'lcr', channels: ['L', 'C', 'R'] },
  { value: 'lcr_sub', channels: ['L', 'C', 'R', 'Sub'] },
  { value: '5.1', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs'] },
  { value: '7.1', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs', 'Lb', 'Rb'] },
  { value: '7.1.2', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs', 'Lb', 'Rb', 'Ltf', 'Rtf'] },
];
export const busChannelsFor = (mode) => OUTPUT_MODES.find((m) => m.value === mode)?.channels || [];

// The device type to give gear imported from a Stockwire product, from its category path.
// A stagebox / snake / multicore / IO / splitter product becomes digital_stagebox or
// analog_stagebox (digital when the category or name also names a digital transport:
// dante/dsnake/avb/madi). Classifying stageboxes correctly is what lets the soft-patch
// input-domain filter (backend console_input_devices) recognise imported stageboxes
// instead of letting them fall through to 'other' and be silently excluded.
export function deviceTypeFromCategory(category, name = '') {
  const c = String(category || '').toLowerCase();
  // Both the category and the product name are considered: a "Cameras" row named "PTZ" is a PTZ
  // camera, and an "I/O" row named "IO rack" is a stagebox. The name also carries the digital
  // transport hint (dante/dsnake/avb/madi) that promotes a stagebox to digital.
  const hay = `${c} ${String(name || '').toLowerCase()}`;
  if (/ptz/.test(hay)) return 'ptz_camera';
  if (/camera/.test(hay)) return 'camera';
  if (/projector/.test(hay)) return 'projector';
  if (/screen|display|monitor|led wall/.test(hay)) return 'screen';
  if (/switcher|vision mixer/.test(hay)) return 'switcher';
  if (/mixer|console/.test(hay)) return 'mixer';
  if (/stage\s?box|snake|multicore|splitter|\b(?:i\/o|io)\b/.test(hay)) {
    return /digital|dante|dsnake|d-snake|avb|madi/.test(hay)
      ? 'digital_stagebox'
      : 'analog_stagebox';
  }
  return 'other';
}

// The output patch points a speaker can be fed from: each point of each output's chain, labelled
// "output - label or connector - device" and valued with the legacy point id the element links to.
export function outputPointOptions(devices, edges) {
  const names = new Map(devices.map((d) => [d.id, d.name]));
  const options = [];
  for (const out of devices.filter((d) => d.kind === 'output')) {
    for (const edge of edges) {
      const attrs = edge.attributes || {};
      if (attrs.chain !== out.id) continue;
      const point = attrs.first_point || attrs;
      if (!point.point_id) continue;
      const device = names.get(attrs.first_point ? edge.src_device_id : edge.dst_device_id);
      const bits = [out.name, point.patch_label || point.connector, device].filter(Boolean);
      options.push({ value: point.point_id, label: bits.join(' · ') });
    }
  }
  return options;
}

// Stereo pairing links two neighbouring channels (odd/even) as the L and R of one source. The pair
// is stored on both rows (stereo + stereo_channel = the other's number) and the lower number is
// L. The label gets a " L"/" R" suffix on both rows; the suffix is stripped first so toggling or
// renumbering never stacks suffixes. The partner is created when it does not exist yet, with just
// its number and name: input type, connector, patch and socket are per leg (each is its own
// preamp, possibly on another stagebox). What the link binds is done by the server once linked:
// the secondary follows the primary's name (keeping its side: "Keys L" -> "Keys R"), colour,
// instrument group and +48V, so the secondary's 48V checkbox is read-only. Unpairing clears both
// rows but leaves the labels the user may have edited.
export const stripStereoSuffix = (label) => (label || '').replace(/\s+(L|R)$/, '');

export function stereoPairPlan(channel, channels, on) {
  const attrs = channel.attributes || {};
  const number = Number(attrs.channel_number);
  const partnerNumber = Number(attrs.stereo_channel) || (number % 2 === 0 ? number - 1 : number + 1);
  const partner =
    channels.find((c) => c.id !== channel.id && c.attributes?.channel_number === partnerNumber) || null;
  if (!on) {
    return {
      partner,
      main: { attributes: { stereo: false, stereo_channel: null } },
      partnerChanges: partner ? { attributes: { stereo: false, stereo_channel: null } } : null,
      partnerCreate: null,
    };
  }
  const lowerIsMain = number < partnerNumber;
  const base = stripStereoSuffix(channel.name) || `Input ${number}`;
  // Each leg is its own preamp: input type, connector and +48V are NOT copied to the partner.
  return {
    partner,
    partnerNumber,
    main: {
      name: `${base} ${lowerIsMain ? 'L' : 'R'}`,
      attributes: { stereo: true, stereo_channel: partnerNumber },
    },
    partnerChanges: partner
      ? {
          name: `${base} ${lowerIsMain ? 'R' : 'L'}`,
          attributes: { stereo: true, stereo_channel: number },
        }
      : null,
    partnerCreate: partner
      ? null
      : {
          channel_number: partnerNumber,
          source_label: `${base} ${lowerIsMain ? 'R' : 'L'}`,
          stereo: true,
          stereo_channel: number,
        },
  };
}

// The L/R badge of a stereo channel and whether its partner sits directly above or below it, for
// the link line between the two rows. A channel whose partner is gone reads as mono.
export function stereoView(channel, channels) {
  const attrs = channel.attributes || {};
  // The console link (job lists) is authoritative when present: primary = L, secondary = R.
  if (attrs.is_stereo_linked && attrs.stereo_partner_id) {
    const partner = channels.find((c) => c.id === attrs.stereo_partner_id || c.attributes?.legacy_id === attrs.stereo_partner_id);
    const isL = attrs.stereo_link_role === 'primary';
    const idx = channels.findIndex((c) => c.id === channel.id);
    return {
      linked: !!partner,
      isL,
      partner: partner?.attributes?.channel_number ?? attrs.stereo_channel,
      top: isL && channels[idx + 1]?.id === partner?.id,
      bottom: !isL && channels[idx - 1]?.id === partner?.id,
    };
  }
  if (!attrs.stereo || !attrs.stereo_channel) return { linked: false };
  const isL = attrs.channel_number < attrs.stereo_channel;
  const idx = channels.findIndex((c) => c.id === channel.id);
  const partner = channels.find((c) => c.attributes?.channel_number === attrs.stereo_channel);
  return {
    linked: !!partner,
    isL,
    partner: attrs.stereo_channel,
    top: isL && channels[idx + 1]?.id === partner?.id,
    bottom: !isL && channels[idx - 1]?.id === partner?.id,
  };
}

// The propose-mixer response as the dialog shows it: the list's need and one suggestion row per
// candidate console (the candidate's product_id is the row id the picker uses).
export const proposalFromResponse = (data) => ({
  need: data?.need || null,
  suggestions: (data?.candidates || []).map((c) => ({ ...c, id: c.product_id })),
});

// A mixer product's size from its Stockwire specs: the spec keys differ between categories (a
// console has inputs/outputs, a stagebox sb_inputs/sb_outputs), so both are read. null means the
// product does not say, and the user types it instead.
export function mixerSpecsOf(product) {
  const specs = product?.specs || {};
  return { inputs: specs.inputs ?? specs.sb_inputs ?? null, buses: specs.outputs ?? specs.sb_outputs ?? null };
}

// The empty inputs and outputs a list needs to match its mixer. It only ever adds: existing
// channels keep their numbers and outputs, so nothing a user filled in can be lost. A stereo bus
// is two mixer outputs (L and R), so buses are counted in output channels, not rows.
export function mixerSlotsToAdd(channels, outputs, wantInputs, wantBuses) {
  const top = channels.reduce((m, c) => Math.max(m, Number(c.attributes?.channel_number) || 0), 0);
  const missingInputs = Math.max(0, wantInputs - channels.length);
  const used = outputs.reduce((sum, o) => sum + (busChannelsFor(o.attributes?.mode).length || 1), 0);
  const missingBuses = Math.max(0, wantBuses - used);
  return {
    channels: Array.from({ length: missingInputs }, (_, i) => ({ channel_number: top + i + 1 })),
    outputs: Array.from({ length: missingBuses }, (_, i) => ({ name: `Out ${outputs.length + i + 1}`, mode: 'mono' })),
  };
}

// A console's native stereo input row: one stereo row with no partner (see nativeStereoPlan).
const isNativeStereo = (c) => !!c?.attributes?.stereo && !c?.attributes?.stereo_channel;

// What importing a Stockwire mixer adds to a list. `summary` is the console summary returned after
// the product's specs.mixer was read into the list's profile, or null when the product has none
// (then the old padding applies: empty inputs and empty mono outputs up to the flat counts). A
// bus-pool console gets empty inputs up to its DSP mono strips and NO pre-made buses: the pool is a
// budget the engineer spends (20 empty mono buses would burn 20 of a GLD-80's 30 slots before a
// single stereo IEM mix was made). A fixed-routing console (CQ-18T, Qu, ...) has no pool, so its
// buses are not a budget: they are the desk's fixed hardware and are all created, from
// profile.fixed_buses, and its native stereo inputs follow the mono strips (see fixedConsolePlan).
// `slots` is the pool size for the user message.
export function mixerImportPlan(channels, outputs, want, summary) {
  const profile = summary?.profile;
  if (!profile?.bus_pool) {
    if (profile && (profile.dsp_inputs?.mono || profile.dsp_inputs?.stereo || profile.fixed_buses)) {
      return { ...fixedConsolePlan(channels, outputs, want, profile), busPool: false, slots: null };
    }
    return { ...mixerSlotsToAdd(channels, outputs, want.inputs, want.buses), busPool: false, slots: null };
  }
  const mono = profile.dsp_inputs?.mono || 0;
  // With a mono count the padding fills the FREE numbers of the mono strips 1..mono only, up to
  // that many mono rows: a number past them is a native stereo input or no strip at all on the
  // desk, and a row already there (a stereo row, a channel 40 in a short list) is never
  // duplicated or pushed past. Without one, the old count-based padding applies.
  const add = mono
    ? { channels: monoPadding(channels, mono) }
    : mixerSlotsToAdd(channels, outputs, want.inputs, 0);
  // A bus-pool desk (GLD) also has native stereo inputs, numbered after the mono strips two
  // numbers each (GLD-80: ST 1 = 45/46, ST 2 = 47/48). Link maps 45 / 47 onto the console's
  // stereo input strips, so they are named like any other input.
  const stereo = nativeStereoToAdd(channels, mono, Number(profile.dsp_inputs?.stereo) || 0, add.channels);
  return {
    channels: [...add.channels, ...stereo.create],
    outputs: [],
    busPool: true,
    slots: profile.bus_pool.total_slots,
    stereoSkipped: stereo.blocked.length,
  };
}

// Empty mono rows for the free numbers in 1..mono, until the list holds `mono` mono rows.
function monoPadding(channels, mono) {
  const taken = new Set(channels.map((c) => Number(c.attributes?.channel_number)).filter(Boolean));
  let missing = mono - channels.filter((c) => !isNativeStereo(c)).length;
  const add = [];
  for (let n = 1; n <= mono && missing > 0; n += 1) {
    if (taken.has(n)) continue;
    add.push({ channel_number: n });
    missing -= 1;
  }
  return add;
}

// The native stereo input strips a list still lacks, for a mixer import (the whole plan: `create`
// is what the import adds, `blocked` what it had to skip). Only free numbers are
// used (see nativeStereoPlan): an import never moves or removes a row, so an input whose numbers
// are taken is left for the "Add stereo inputs" action, which can clear empty rows out of the way.
// `pending` are rows the same import is about to create (the mono padding), so they count as taken.
function nativeStereoToAdd(channels, mono, stereo, pending = []) {
  const taken = [...channels, ...pending.map((c) => ({ attributes: c }))];
  return nativeStereoPlan(taken, { dsp_inputs: { mono, stereo } });
}

// Where a console's native stereo inputs go in a channel list, and what is in the way.
//
// Each native stereo input takes TWO channel numbers right after the mono strips, as the desk
// labels it (GLD-80: 44 mono, ST 1 = 45/46, ST 2 = 47/48; CQ-18T: ST 1 = 17/18, ...), but stays
// ONE row: `stereo: true` with no `stereo_channel` partner, carrying the first number. The numbers
// are fixed: Link writes channel 45 onto ST 1's strip and 47 onto ST 2's whatever the row is
// (`ConsoleCaps.strip_index`), so a stereo row anywhere else is never named on the desk.
//
// Returns what to do for each input the list does not hold at its number yet:
// - `create`: a new row `{ channel_number, source_label: 'ST k', stereo: true }`;
// - `move`: an existing native stereo row at a wrong number (an older import put them after the
//   last channel), renumbered `{ id, from, to, label }` so its name and patch are kept;
// - `remove`: ids of EMPTY rows sitting on the input's two numbers (`isEmpty(row)` says which;
//   by default none is), deleted to make room (an older 48-mono GLD list padded 45..48);
// - `blocked`: `{ label, numbers, rows }` when a row that is not empty holds one of the numbers.
//   Nothing is changed for that input: the engineer moves those channels first.
export function nativeStereoPlan(channels, profile, isEmpty = () => false) {
  const mono = Number(profile?.dsp_inputs?.mono) || 0;
  const stereo = Number(profile?.dsp_inputs?.stereo) || 0;
  const plan = { create: [], move: [], remove: [], blocked: [] };
  if (stereo <= 0) return plan;
  const num = (c) => Number(c.attributes?.channel_number) || 0;
  const target = (k) => mono + 2 * k - 1;
  const isTarget = (n) => n > mono && (n - mono) % 2 === 1 && (n - mono + 1) / 2 <= stereo;

  const placed = new Map();
  for (const c of channels) {
    if (isNativeStereo(c) && isTarget(num(c)) && !placed.has(num(c))) placed.set(num(c), c);
  }
  const used = new Set(placed.values());
  const spare = channels
    .filter((c) => isNativeStereo(c) && !used.has(c))
    .sort((a, b) => num(a) - num(b));
  const removing = new Set();
  for (let k = 1; k <= stereo; k += 1) {
    const at = target(k);
    if (placed.has(at)) continue;
    // A spare stereo row already on this input's numbers is the one to move; else the lowest.
    const onSpot = spare.findIndex((c) => num(c) === at || num(c) === at + 1);
    const pick = onSpot >= 0 ? onSpot : 0;
    const candidate = spare[pick];
    const inTheWay = channels.filter(
      (c) => c !== candidate && !removing.has(c) && !used.has(c) && (num(c) === at || num(c) === at + 1),
    );
    const kept = inTheWay.filter((c) => !c.id || !isEmpty(c));
    if (kept.length) {
      plan.blocked.push({ label: `ST ${k}`, numbers: [at, at + 1], rows: kept });
      continue;
    }
    for (const c of inTheWay) {
      removing.add(c);
      plan.remove.push(c.id);
    }
    if (candidate) {
      spare.splice(pick, 1);
      used.add(candidate);
      plan.move.push({ id: candidate.id, from: num(candidate), to: at, label: `ST ${k}` });
    } else {
      plan.create.push({ channel_number: at, source_label: `ST ${k}`, stereo: true });
    }
  }
  return plan;
}

// Inputs and buses for a fixed-routing console, from its profile.
//
// Inputs: mono strips 1..dsp_inputs.mono, then one strip per native stereo input numbered after the
// mono ones, two numbers each (CQ-18T: 1-16 mono, 17/18 = "ST 1", 19/20 = "ST 2", ...). A native stereo input is a single strip that is
// already stereo, so it is created with `stereo: true` and no `stereo_channel` partner and never
// goes through the mono link rules (which cap the pair at dsp_inputs.mono). Missing strips are
// found by channel number, not by count, so re-running the import never duplicates or renumbers
// anything the engineer already has. The flat `want.inputs` is only used when the profile gives no
// mono count.
//
// Buses: every fixed bus the desk has (fixed_buses: aux mono/stereo, groups, matrix, main, FX
// sends), minus what the list already holds of each role. A stereo aux is one row, matching how
// fixed_buses counts it (aux_stereo is its own capacity, not two mono slots). When the profile has
// no fixed_buses the typed/flat bus count is used as before.
export function fixedConsolePlan(channels, outputs, want, profile) {
  const mono = Number(profile.dsp_inputs?.mono) || Number(want.inputs) || 0;
  const stereo = Number(profile.dsp_inputs?.stereo) || 0;
  const have = new Set(channels.map((c) => Number(c.attributes?.channel_number)).filter(Boolean));
  const add = [];
  for (let n = 1; n <= mono; n += 1) if (!have.has(n)) add.push({ channel_number: n });
  const native = nativeStereoToAdd(channels, mono, stereo, add);
  add.push(...native.create);
  const stereoSkipped = native.blocked.length;

  const fb = profile.fixed_buses;
  if (!fb) {
    return { channels: add, outputs: mixerSlotsToAdd(channels, outputs, 0, want.buses).outputs, stereoSkipped };
  }
  const wanted = [
    { role: 'aux', mode: 'mono', count: fb.aux_mono, label: 'Aux' },
    { role: 'aux', mode: 'stereo', count: fb.aux_stereo, label: 'Aux' },
    { role: 'group', mode: 'mono', count: fb.groups, label: 'Group' },
    { role: 'matrix', mode: 'mono', count: fb.matrix, label: 'Matrix' },
    { role: 'main', mode: 'stereo', count: fb.main, label: 'Main' },
    { role: 'fx_send', mode: 'mono', count: fb.fx_sends, label: 'FX Send' },
  ];
  const created = [];
  for (const spec of wanted) {
    const same = (o) =>
      (o.attributes?.role || 'aux') === spec.role &&
      (o.attributes?.mode === 'stereo' || o.attributes?.mode === 'lcr') === (spec.mode === 'stereo');
    const missing = Math.max(0, (Number(spec.count) || 0) - outputs.filter(same).length);
    // Names continue after the rows already there, across both aux modes, so "Aux 1..n" never repeats.
    const named = outputs.filter((o) => (o.attributes?.role || 'aux') === spec.role).length;
    const batched = created.filter((o) => o.role === spec.role).length;
    for (let i = 0; i < missing; i += 1) {
      const index = named + batched + i + 1;
      created.push({
        name: spec.count === 1 && spec.role === 'main' ? spec.label : `${spec.label} ${index}`,
        mode: spec.mode,
        role: spec.role,
      });
    }
  }
  return { channels: add, outputs: created, stereoSkipped };
}

// How much of each port of a device the graph's connections use. A port with a channel count
// (a stagebox's 32 XLR inputs) is used up channel by channel; any other port takes one connection
// per edge up to its max_connections (default 1), the same limits topology.py enforces when a
// connection is made. An "in" port counts the edges that end on it, an "out" port those that
// start there, and a "both" port either; the port id is what an edge names in src_port/dst_port.
export function portUsage(device, edges) {
  return (device?.ports || []).map((port) => {
    const mine = edges.filter(
      (e) =>
        (port.direction !== 'in' && e.src_device_id === device.id && e.src_port === port.id) ||
        (port.direction !== 'out' && e.dst_device_id === device.id && e.dst_port === port.id),
    );
    const byChannel = port.channels != null;
    return {
      id: port.id,
      direction: port.direction,
      connector: port.connector || '',
      capacity: byChannel ? Number(port.channels) : Number(port.max_connections || 1),
      used: byChannel ? mine.reduce((sum, e) => sum + Number(e.channels || 1), 0) : mine.length,
    };
  });
}

// Which value a device's weight or power really uses, for the hint under the field: the number
// from the linked Stockwire product, the one typed in here, or none. `source` is what the server's
// effective values report (stockwire | manual | null), so a value typed in the dialog is still
// shown as the Stockwire one until it is saved.
export function physicalHintKey(effective, valueKey, sourceKey) {
  const source = effective?.[sourceKey];
  if (source === 'stockwire') return { key: 'devices.stockwireInUse', value: effective[valueKey] };
  if (source === 'manual') return { key: 'devices.manualInUse' };
  return { key: 'devices.notSet' };
}

// Whether a device is used by nothing but one channel's source link, so replacing or clearing that
// source can remove it instead of leaving an orphan. Any connection of the device (a chain step, a
// plot link, power) or another node that names it as its source keeps it.
export function isOrphanedBySource(deviceId, channelId, devices, edges) {
  if (edges.some((e) => e.src_device_id === deviceId || e.dst_device_id === deviceId)) return false;
  return !devices.some((d) => d.id !== channelId && d.attributes?.source_device_id === deviceId);
}

// Fader layout draft: {"layer:bank:fader": stripId}. It is the WHOLE layout, not a set of pins on top
// of an automatic fill: a slot that is not in the draft is a blank fader and a strip that is in no
// slot is *unplaced* (it waits in the tray). The server's default fill is only a starting point
// (the map has `custom: false` until a layout is stored) and is laid out again only by "Auto fill"
// / "Place unplaced". A strip may sit on SEVERAL faders (an input on layers 1 and 3, a mix master
// on both banks): placements are simply slots that hold the same id. 'empty' is accepted from older
// saved layouts and means the same as an absent slot.
const holds = (draft, slot) => {
  const value = (draft || {})[slot];
  return !value || value === 'empty' ? null : value;
};

// Put `choice` on `slot`: a strip id (an extra placement; its other faders stay) or 'empty' / null
// (leave this fader blank). `_fader` is unused now (kept so older callers keep working).
export function applyFaderChoice(draft, slot, choice, _fader = null) {
  const next = { ...(draft || {}) };
  if (choice && choice !== 'empty') next[slot] = choice;
  else delete next[slot];
  return next;
}

// Every fader a strip sits on, in surface order: [{slot, layer, bank, fader}]. With a `draft` (while
// editing) that is the draft's own view; with `draft` null it is the saved map as the server sent it.
export function stripPlacements(draft, fader, stripId) {
  const out = [];
  for (const layer of fader?.layers || []) {
    for (const bank of layer.banks) {
      for (const cell of bank.strips) {
        const here = draft ? holds(draft, cell.slot) === stripId : cell.id === stripId;
        if (here) out.push({ slot: cell.slot, layer: layer.layer, bank: bank.label || bank.id, fader: cell.fader });
      }
    }
  }
  return out;
}

// Strips that sit on no fader (the tray's "unplaced"): `strips` is the map's strip list; hidden
// strips (built-in FX nobody set up) are not counted, they are offered separately.
export function unplacedStrips(draft, fader, strips = fader?.strips || []) {
  return strips.filter((st) => !st.hidden && stripPlacements(draft, fader, st.id).length === 0);
}

// Drag and drop on the fader map. `from` is {slot} (a cell was dragged) or {strip} (one was dragged
// from the strip tray). From the tray the strip is ADDED on `toSlot`; whatever sat there loses that
// placement (and is unplaced if it had no other). A dragged cell MOVES its strip (the displaced
// strip, if any, swaps into the fader it came from); with `copy` (Alt/Option or Ctrl/Cmd held) it is
// copied instead and stays put. Other placements of the strip are never touched. Dropping a cell on
// itself, or dragging a blank cell, changes nothing.
export function moveFaderStrip(draft, _fader, from, toSlot, { copy = false } = {}) {
  const stripId = from.slot ? holds(draft, from.slot) : from.strip;
  if (!stripId || from.slot === toSlot) return draft;
  const displaced = holds(draft, toSlot);
  if (displaced === stripId && !from.slot) return draft; // already there
  const next = applyFaderChoice(draft, toSlot, stripId);
  if (from.slot && !copy) {
    if (displaced && displaced !== stripId) next[from.slot] = displaced;
    else delete next[from.slot];
  }
  return next;
}

// Take one fader's placement away (the cell menu's "Remove from this fader"): that fader goes blank
// and the strip's other placements stay. The strip does not reappear anywhere else.
export function removeFaderPlacement(draft, _fader, slot) {
  if (!(slot in (draft || {}))) return draft;
  const next = { ...draft };
  delete next[slot];
  return next;
}

// Dropping on the tray: a dragged cell loses just its own placement; a strip dragged from the tray
// itself (a no-op drop) loses every placement it has.
export function unpinFaderStrip(draft, fader, from) {
  if (from.slot) return removeFaderPlacement(draft, fader, from.slot);
  if (!from.strip) return draft;
  return Object.fromEntries(Object.entries(draft || {}).filter(([, value]) => value !== from.strip));
}

// The draft a loaded fader map starts from: EVERY placed cell, whether the map is a stored layout
// or the live starting point. That is what makes the first edit a take-over: the whole starting
// point is stored with the edit, so nothing the engineer did not touch disappears.
export function faderDraftFromMap(fader) {
  const draft = {};
  for (const layer of fader?.layers || []) {
    for (const bank of layer.banks) {
      for (const cell of bank.strips) {
        if (cell.id) draft[cell.slot] = cell.id;
      }
    }
  }
  return draft;
}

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

// --- strip picker (DCA members, FX sends, auto patch) -------------------------------------------
// A big console has 100+ strips, so a plain multi-select is unusable. These pure helpers back the
// StripPicker dialog: a number-range box ("1-16, 20, 24-32"), text/kind/group filters and a
// shift-click range.

// "1-16, 20; 24–32" -> [1..16, 20, 24..32] (sorted, unique). Junk tokens are skipped; a reversed
// range ("8-5") is read forwards; a range wider than `cap` is cut so a typo cannot hang the page.
export function parseNumberRanges(text, cap = 2000) {
  const out = new Set();
  for (const token of String(text || '').split(/[\s,;]+/)) {
    const m = token.match(/^(\d+)(?:[-–](\d+))?$/);
    if (!m) continue;
    let a = Number(m[1]);
    let b = m[2] == null ? a : Number(m[2]);
    if (a > b) [a, b] = [b, a];
    for (let n = a; n <= Math.min(b, a + cap); n += 1) out.add(n);
  }
  return [...out].sort((x, y) => x - y);
}

// The channel numbers an input strip stands for: "7" -> [7], a ganged pair "1-2" -> [1, 2]. Other
// kinds (FX, mixes, DCAs) have none, so a range never selects them.
export function stripChannelNumbers(item) {
  if (item?.kind !== 'input') return [];
  const m = String(item.number ?? '').match(/^(\d+)(?:-(\d+))?$/);
  if (!m) return [];
  return m[2] == null ? [Number(m[1])] : [Number(m[1]), Number(m[2])];
}

// Ids of the items a range string covers (inputs only, matched by channel number).
export function idsInRanges(items, text) {
  const wanted = new Set(parseNumberRanges(text));
  if (!wanted.size) return [];
  return (items || []).filter((i) => stripChannelNumbers(i).some((n) => wanted.has(n))).map((i) => i.id);
}

// Filter picker items by free text (label or number), kinds (empty = all) and instrument group.
export function filterStripItems(items, { query = '', kinds = [], group = '' } = {}) {
  const q = String(query || '').trim().toLowerCase();
  const kindSet = new Set(kinds || []);
  return (items || []).filter((i) => {
    if (kindSet.size && !kindSet.has(i.kind)) return false;
    if (group && i.group !== group) return false;
    if (!q) return true;
    return `${i.number ?? ''} ${i.label ?? ''}`.toLowerCase().includes(q);
  });
}

// Shift-click: every id between two clicked rows (inclusive) in the visible order.
export function rangeBetween(order, fromId, toId) {
  const a = order.indexOf(fromId);
  const b = order.indexOf(toId);
  if (a === -1 || b === -1) return toId == null ? [] : [toId];
  return order.slice(Math.min(a, b), Math.max(a, b) + 1);
}

// Selection edits that only touch the visible rows (so "all" under a filter selects what you see).
export const selectIds = (selected, ids) => [...new Set([...(selected || []), ...ids])];
export const deselectIds = (selected, ids) => (selected || []).filter((id) => !new Set(ids).has(id));
export function invertIds(selected, visibleIds) {
  const on = new Set(selected || []);
  const visible = new Set(visibleIds);
  return [...(selected || []).filter((id) => !visible.has(id)), ...visibleIds.filter((id) => !on.has(id))];
}

// A click on a selection row: a plain click toggles it, a shift-click toggles everything between the
// anchor (the last row clicked) and this one over the VISIBLE rows, to the state the clicked row is
// switching to. Returns the new selection and the new anchor.
export function toggleRowSelection(selected, { id, shift = false, ctrl = false, anchor = null, visibleIds = [] }) {
  const isOn = new Set(selected || []).has(id);
  if (shift && anchor != null && anchor !== id && visibleIds.includes(anchor) && visibleIds.includes(id)) {
    const span = rangeBetween(visibleIds, anchor, id);
    return { selected: isOn ? deselectIds(selected, span) : selectIds(selected, span), anchor: id };
  }
  // Ctrl/Cmd click toggles this row in and out of the selection, leaving the rest intact — the way to
  // add several non-adjacent rows (e.g. a handful of channels for auto patch) without losing the rest.
  if (ctrl) {
    return { selected: isOn ? deselectIds(selected, [id]) : selectIds(selected, [id]), anchor: id };
  }
  // A plain click switches to this row only, replacing the selection — clicking a bus or input should
  // move the patch focus to it, not accumulate. Use Ctrl/Cmd or Shift to build a multi-selection.
  return { selected: [id], anchor: id };
}

// Ids in channel-number order (what auto patch wants: the order is the order of the sockets).
export const orderByNumber = (ids, numbers) => [...(ids || [])].sort((a, b) => (numbers.get(a) ?? 0) - (numbers.get(b) ?? 0));

// The first `max` selected items for the collapsed chip row, and how many more there are.
export function summariseSelection(items, selected, max = 6) {
  const byId = new Map((items || []).map((i) => [i.id, i]));
  const rows = (selected || []).map((id) => byId.get(id)).filter(Boolean);
  return { shown: rows.slice(0, max), more: Math.max(0, rows.length - max), total: rows.length };
}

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

// --- bus endpoints (stereo buses, several outputs per bus) -----------------------------------------
// A bus leaves from one or more endpoints; one endpoint is 1 socket (mono), 2 adjacent sockets (stereo
// L, R) or 3 (LCR). The server claims the following sockets when it is given only the first one.
export const BUS_WIDTH = { mono: 1, stereo: 2, lcr: 3 };
// "L 9, R 10" for `span` sockets from `first` (stereo L R, LCR L C R); '' for one socket.
export function pairSidesText(first, span) {
  const sides = SIDES[span];
  if (!sides || span < 2) return '';
  return sides.map((side, i) => `${side} ${Number(first) + i}`).join(', ');
}
export const busWidth = (mode) => BUS_WIDTH[mode] || 1;
const SIDES = { 1: [''], 2: ['L', 'R'], 3: ['L', 'C', 'R'] };

// "3–4" for adjacent sockets, "3 / 7" otherwise.
export function socketRunText(sockets) {
  const nums = [...(sockets || [])].map(Number);
  if (!nums.length) return '';
  const sorted = [...nums].sort((a, b) => a - b);
  const adjacent = sorted.every((n, i) => i === 0 || n === sorted[i - 1] + 1);
  if (nums.length === 1) return String(nums[0]);
  return adjacent ? `${sorted[0]}–${sorted.at(-1)}` : nums.join(' / ');
}

// One endpoint as a chip label: "AR2412 · Out 3–4" ("Out" keeps the port's direction word).
export function endpointLabel(endpoint, deviceNames, { out = 'Out' } = {}) {
  const refs = endpoint?.refs || [];
  if (!refs.length) return '';
  const name = deviceNames?.get(refs[0].device_id) || '?';
  return `${name} · ${out} ${socketRunText(refs.map((r) => r.socket))}`;
}

// "L 3, R 4" for a stereo endpoint, "3" for mono.
export function endpointSides(endpoint, mode) {
  const refs = endpoint?.refs || [];
  const sides = SIDES[Math.min(Math.max(refs.length, 1), 3)];
  if (busWidth(mode) === 1 && refs.length <= 1) return String(refs[0]?.socket ?? '');
  return refs.map((r, i) => `${sides[i] || ''} ${r.socket}`.trim()).join(', ');
}

// Endpoints that have fewer sockets than the bus's current mode needs (a mono bus switched to
// stereo after it was patched): [{endpoint, have, need}].
export function endpointShortages(bus) {
  const need = busWidth(bus?.mode);
  return (bus?.out_endpoints || [])
    // a one-sided (L or R only) endpoint is one socket by design, not a shortage
    .filter((e) => !e.side && (e.refs || []).length < need)
    .map((endpoint) => ({ endpoint, have: (endpoint.refs || []).length, need }));
}

// The run of sockets a tap on `socket` would claim for a bus of `width`: all must exist on the port,
// be free (or already this bus's own). Returns the socket rows, or null when it does not fit.
export function busRunAt(socketRows, socket, width, ownerId = null) {
  const bySocket = new Map((socketRows || []).map((r) => [r.socket, r]));
  const run = [];
  for (let i = 0; i < Math.max(1, width); i += 1) {
    const row = bySocket.get(socket + i);
    if (!row || (row.owner && row.owner !== ownerId)) return null;
    run.push(row);
  }
  return run;
}

// A plan row from the auto patch preview, in signal order (#263, section 8): an input socket feeds
// the strip ("In 12 → Ch 5"), a strip or bus feeds an output socket ("Ch 5 → Out 12", a stereo bus
// "Mix 2 → Out 3–4"). `input` is true for the dsp_source field; `inWord` / `outWord` are translated.
export function planRowText(row, prefix, { input = false, inWord = 'In', outWord = 'Out' } = {}) {
  const who = `${prefix} ${row.channel_number ?? ''}${row.name ? ` ${row.name}` : ''}`;
  const sockets = socketRunText(row.sockets?.length ? row.sockets : [row.socket]);
  const text = input ? `${inWord} ${sockets} → ${who}` : `${who} → ${outWord} ${sockets}`;
  return text.replace(/\s+/g, ' ').trim();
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

// --- history step names -----------------------------------------------------------------------------
// The server sends `action` (the route's function name: "update_channel"). It is translated through
// `history.actions.<action>`; unknown ones are composed from `history.verbs.<verb>` +
// `history.nouns.<noun>` (split at the first underscore); the English `label` is the last resort.
// `tr` = { has(key), t(key) } so the helper stays free of vue-i18n.
export function historyStepLabel(entry, tr) {
  const action = String(entry?.action || '');
  if (action && tr.has(`history.actions.${action}`)) return tr.t(`history.actions.${action}`);
  const i = action.indexOf('_');
  const verb = i > 0 ? action.slice(0, i) : action;
  const noun = i > 0 ? action.slice(i + 1) : '';
  if (verb && tr.has(`history.verbs.${verb}`)) {
    const v = tr.t(`history.verbs.${verb}`);
    if (!noun) return v;
    if (tr.has(`history.nouns.${noun}`)) return `${v} ${tr.t(`history.nouns.${noun}`)}`;
  }
  return entry?.label || action.replace(/_/g, ' ');
}

// Body of PUT .../soft-patch/bulk that clears the sockets of the given channels / buses.
export function bulkClearBody(field, ids) {
  const info = softFieldInfo(field);
  return { field, assignments: ids.map((id) => ({ [info.idKey]: id, ref: null })) };
}

// Sockets of one OUTPUT port with whoever holds each: a channel's direct out or a bus (a socket
// carries one or the other). `ownerKind` says which, `ownerLabel` is what the grid prints ("Ch 3",
// "Mix 2"); the input side uses portSockets.
// `names` ({channels, buses}: id -> name) fills `ownerName`, the routed strip's name for the grid; a
// stereo bus's socket also says which half it carries ("Main L").
export function portSocketsOut(sockets, devicePort, channelNumbers, busNumbers, { ch = 'Ch', mix = 'Mix', names = null } = {}) {
  if (!devicePort) return [];
  return (sockets || [])
    .filter((x) => x.device_id === devicePort.device_id && x.port_id === devicePort.port_id)
    .sort((a, b) => a.socket - b.socket)
    .map((x) => {
      const channelId = x.direct_out_channel_id || null;
      const busId = x.out_socket_bus_id || null;
      const owner = channelId || busId;
      const ownerKind = channelId ? 'channel' : busId ? 'bus' : null;
      const num = channelId ? channelNumbers?.get(channelId) : busId ? busNumbers?.get(busId) : null;
      const name = String((channelId ? names?.channels?.get(channelId) : busId ? names?.buses?.get(busId) : '') || '').trim();
      const side = channelId ? x.direct_out_side || '' : busId ? x.out_socket_side || '' : '';
      return {
        ...x,
        owner,
        ownerKind,
        ownerNumber: num ?? null,
        ownerLabel: owner ? `${channelId ? ch : mix} ${num ?? '?'}` : '',
        ownerName: name ? (side ? `${name} ${side}` : name) : '',
      };
    });
}

// The first free socket of a port at or after `from` (1 when none is free, so the field is never empty).
export function firstFreeSocket(socketRows, from = 1) {
  return socketRows.find((s) => s.socket >= from && !s.owner)?.socket ?? 1;
}

// Rows [start, end) of a long list for the paged socket grid (page is 1-based).
export const pageOf = (rows, page, size = 64) => rows.slice((page - 1) * size, page * size);

// What the expansion editor sends: drop empty cards and keep only the fields the API takes.
export function expansionPayload(cards) {
  return (cards || [])
    .map((c) => ({
      protocol: String(c.protocol || '').trim().toLowerCase(),
      channels_in: Math.max(0, Number(c.channels_in) || 0),
      channels_out: Math.max(0, Number(c.channels_out) || 0),
    }))
    .filter((c) => c.protocol && (c.channels_in || c.channels_out));
}

// Largest channel count a port allows on one side (side-specific limit, else the total), or null.
export function expansionLimit(port, side) {
  const specific = side === 'in' ? port?.max_channels_in : port?.max_channels_out;
  return specific ?? port?.max_channels ?? null;
}

// Expansion ports as the manual profile form edits them, and back (numbers or null, never '').
export const expansionFormRows = (ports) =>
  (ports || []).map((p) => ({
    protocol: p.protocol || '',
    slots: p.slots ?? null,
    max_channels: p.max_channels ?? null,
    max_channels_in: p.max_channels_in ?? null,
    max_channels_out: p.max_channels_out ?? null,
  }));
export function expansionFromForm(rows) {
  const n = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Math.max(0, Number(v)));
  return (rows || [])
    .filter((r) => String(r.protocol || '').trim())
    .map((r) => ({
      protocol: String(r.protocol).trim().toLowerCase(),
      slots: n(r.slots),
      max_channels: n(r.max_channels),
      max_channels_in: n(r.max_channels_in),
      max_channels_out: n(r.max_channels_out),
    }));
}

// Icon and class suffix of a fader strip kind (input, fx return, mix, fx send, dca, empty).
export const STRIP_KIND_ICON = {
  input: 'mic',
  fx: 'graphic_eq',
  mix: 'call_split',
  fxsend: 'north_east',
  dca: 'workspaces',
  empty: 'crop_square',
};
export const stripKindIcon = (kind) => STRIP_KIND_ICON[kind] || 'help_outline';


// --- built-in FX engines -------------------------------------------------------------------------------

// Mirrors the server: an engine is "set up" when it has sends, a name other than the default
// "FX n", or a type other than 'other'. Anything else is a built-in placeholder.
export const fxIsConfigured = (engine) =>
  !!(engine?.sends || []).length || (!!engine?.name && !/^FX \d+$/.test(engine.name)) || (engine?.type || 'other') !== 'other';
export const fxConfiguredCount = (list) => (list || []).filter(fxIsConfigured).length;
// Back to the defaults of the engine at `position` (1-based): a built-in engine is reset, not deleted.
export const fxResetEngine = (engine, position) => ({
  ...engine,
  name: `FX ${position}`,
  type: 'other',
  stereo_return: true,
  send_mode: 'mono',
  sends: [],
});


// Everything the console panel shows that can change in ANOTHER browser, boiled down to a short
// string. The panel reloads (debounced) when it changes, so a fader dragged, a DCA renamed, a socket
// patched or a stagebox added elsewhere appears without a refresh. It must therefore cover the list's
// own console settings, each channel's patch and link state, each bus's mode and endpoints, and the
// job's gear (the soft patch offers every device's sockets). The input is the live graph store, which
// the realtime events keep current. A short hash keeps the prop small.
const LIST_CONSOLE_KEYS = [
  'mixer_profile',
  'fader_layout',
  'dca_config',
  'fx_config',
  'bus_sends',
  'expansion_installed',
  'bundled_accessories',
  'mixer_product_id',
  'mixer_inputs',
  'mixer_buses',
];
export function consoleSignatureOf(list, channels, outputs, devices) {
  const attrs = list?.attributes || {};
  const parts = [
    LIST_CONSOLE_KEYS.map((k) => attrs[k] ?? null),
    (outputs || []).map((o) => [
      o.id,
      o.name,
      o.position,
      o.attributes?.mode,
      o.attributes?.role,
      o.attributes?.tap_point ?? null,
      o.attributes?.out_endpoints ?? null,
    ]),
    (channels || []).map((c) => [
      c.id,
      c.name,
      c.attributes?.channel_number,
      c.attributes?.stereo_link_role,
      c.attributes?.is_stereo_linked,
      c.attributes?.stereo_partner_id,
      c.attributes?.instrument_group,
      c.attributes?.phantom_power,
      c.attributes?.dsp_source ?? null,
      c.attributes?.direct_out ?? null,
      c.attributes?.bus_tap_points ?? null,
    ]),
    (devices || [])
      .filter((d) => String(d.legacy_ref || '').startsWith('device:'))
      .map((d) => [d.id, d.name, d.ports ?? null]),
  ];
  const text = JSON.stringify(parts);
  let hash = 5381;
  for (let i = 0; i < text.length; i += 1) hash = ((hash << 5) + hash + text.charCodeAt(i)) | 0;
  return `${text.length}:${(hash >>> 0).toString(36)}`;
}
