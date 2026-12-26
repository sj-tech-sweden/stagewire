// Workspace helpers: domains, the Stockwire catalog, cable port suggestions and gear boxes on the plot.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { positiveDecimal } from '../decimal';
import { gearPresetForDevice } from '../plotObjects';
import { NETWORK_CONNECTORS, portLabelOf } from './chains';
import { portsFromGroups } from './dsnakeLinks';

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

// The footprint in cm: what is stored, or the default for what it is.
export function footprintCm(device, scale = 1) {
  const attrs = device.attributes || {};
  const fallback = defaultBoxCm(device);
  const factor = isPlotElement(device) ? 1 : scale;
  return { w: (attrs.width_cm || fallback.w) * factor, h: (attrs.depth_cm || fallback.h) * factor };
}

// The box on the canvas: never so small that it can't be hit.
export function boxFor(device, zoom, scale = 1) {
  const { w, h } = footprintCm(device, scale);
  return { w: Math.max(MIN_BOX_PX.w, w * zoom), h: Math.max(MIN_BOX_PX.h, h * zoom) };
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
