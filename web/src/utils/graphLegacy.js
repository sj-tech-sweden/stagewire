import { buildCableRows } from './cables';
import { legacyMount } from './placement';
import { defaultBoxCm } from './workspace';

// The plot and the cable list were written against the legacy shapes (channel lists with
// patch points, video lists, plot elements). This rebuilds those shapes from the graph, using
// the legacy ids, so cable keys, saved routes and highlights keep working while the data
// itself comes from the graph.

// The id other things (cable keys, plot element links, saved routes) use for a node: the legacy id
// of a row that came from the old tables, else the node's own id. Video nodes are graph-native and
// keep their old id as `attributes.legacy_id` (the same rule as api/app/domains/graph/ids.py).
export const legacyId = (node) => {
  if (node?.attributes?.legacy_id) return node.attributes.legacy_id;
  const ref = node?.legacy_ref || '';
  const [table, id] = ref.split(':');
  return table && id ? id : node?.id;
};

const VIRTUAL = new Set(['channel', 'channel_list', 'output', 'video_input', 'video_destination', 'video_list', 'dmx_universe', 'rigging_point']);
const byPosition = (a, b) => (a.position || 0) - (b.position || 0);
const byCreated = (a, b) => String(a.created_at).localeCompare(String(b.created_at)) || (a.id < b.id ? -1 : 1);

const LINK_COLUMNS = {
  channel: 'linked_channel_id',
  device: 'linked_device_id',
  patch_point: 'linked_patch_point_id',
  output_point: 'linked_output_point_id',
  video_input: 'linked_video_input_id',
  lens: 'linked_lens_device_id',
  power_node: 'power_node_id',
};

// The ordered channel ids of a plot element (issue #322): an element can own several channels (a
// drum kit), stored as `linked_channel_ids` with `linked_channel_id` mirroring the first. An element
// saved before the list existed has only the single id, read as a list of one. Mirrors
// `channel_links` in api/app/domains/graph/plot_native.py.
export function elementChannelIds(attributes) {
  const attrs = attributes || {};
  const raw = Array.isArray(attrs.linked_channel_ids)
    ? attrs.linked_channel_ids
    : attrs.linked_channel_id
      ? [attrs.linked_channel_id]
      : [];
  return [...new Set(raw.filter(Boolean).map(String))];
}

// A plot element node as the plot page knows it: legacy element id, geometry, appearance and the
// legacy ids of what it links to (a link edge carries them as ``legacy_target``).
export function elementFromNode(node, links = {}, nodes = new Map()) {
  const attrs = node.attributes || {};
  const hung = attrs.rigging_point_id ? nodes.get(attrs.rigging_point_id) : null;
  return {
    id: legacyId(node),
    job_id: node.job_id,
    created_at: node.created_at,
    element_type: attrs.element_type,
    label: attrs.label || '',
    position_x: node.canvas_x_cm ?? 0,
    position_y: node.canvas_y_cm ?? 0,
    rotation: node.canvas_rotation || 0,
    width_cm: attrs.width_cm ?? 60,
    // the footprint's front-to-back size (was height_cm; api graph/placement.py), and the own
    // vertical size, which for a projection screen is its picture height
    depth_cm: attrs.depth_cm ?? 60,
    size_z_cm: node.size_z_cm ?? null,
    image_url: attrs.image_url || '',
    // Stageplot preset instance fields. Missing on every saved plot before presets existed, so
    // each has a neutral default and the canvas/report fall back to the legacy element_type look.
    preset_id: attrs.preset_id || '',
    directional: Boolean(attrs.directional),
    color: attrs.color || '',
    scale: attrs.scale ?? 1,
    stack_order: attrs.stack_order ?? 0,
    coverage_angle_h: attrs.coverage_angle_h ?? 0,
    coverage_distance_m: attrs.coverage_distance_m ?? 0,
    // tilt and mount height are the node's placement columns now (utils/placement.js)
    mount_height_cm: legacyMount(node),
    tilt_deg: Number(node.canvas_pitch) || 0,
    canvas_roll: Number(node.canvas_roll) || 0,
    coverage_angle_v: attrs.coverage_angle_v ?? 0,
    sensitivity_db: attrs.sensitivity_db ?? 0,
    rated_power_w: attrs.rated_power_w ?? 0,
    focal_mm: attrs.focal_mm ?? null,
    power_connector: attrs.power_connector || '',
    rigging_point_id: hung ? legacyId(hung) : null,
    ...Object.fromEntries(Object.entries(LINK_COLUMNS).map(([role, column]) => [column, links[role] || null])),
    // Channels come from the node itself, which keeps their order (it can own several, one link
    // edge each). A node whose attributes carry no channel (an import that only drew the edges)
    // falls back to the channel link edges.
    ...channelColumns(attrs, links),
  };
}

function channelColumns(attrs, links) {
  let ids = elementChannelIds(attrs);
  if (!ids.length) ids = [...new Set((links.channels || (links.channel ? [links.channel] : [])).map(String))];
  return { linked_channel_ids: ids, linked_channel_id: ids[0] || null };
}

export function elementLinks(edges) {
  const links = new Map();
  for (const edge of edges) {
    if (edge.signal !== 'link') continue;
    const attrs = edge.attributes || {};
    if (!links.has(edge.src_device_id)) links.set(edge.src_device_id, {});
    const own = links.get(edge.src_device_id);
    own[attrs.role] = attrs.legacy_target;
    // an element can have one channel edge per channel: keep them all
    if (attrs.role === 'channel' && attrs.legacy_target) (own.channels ||= []).push(attrs.legacy_target);
  }
  return links;
}

export function elementsFromGraph(devices, edges) {
  const links = elementLinks(edges);
  const nodes = new Map(devices.map((d) => [d.id, d]));
  return devices
    .filter((d) => d.kind === 'plot_element')
    .sort(byCreated)
    .map((node) => elementFromNode(node, links.get(node.id) || {}, nodes));
}

// Where an edge that ends on a channel lands on the stage plot. A channel is virtual (no position),
// so the line goes to the mixer that owns the strip, except that a source feeding a soft-patched
// channel (a mic drawn to the strip) lands on the stagebox/card the strip is soft patched to
// (``dsp_source``), since that is where its cable physically plugs in. The soft-patched device's
// own hop into the strip still goes to the mixer: that is the stagebox-to-console link.
export function channelEndpoint(channel, otherEndId, mixerId, deviceIds) {
  const soft = channel?.attributes?.dsp_source?.device_id;
  if (soft && soft !== otherEndId && deviceIds.has(soft)) return soft;
  return mixerId;
}

// A dSnake link: a device-to-device edge between two dSnake-family ports (a stagebox uplink to the
// console or to another box's expander). The test follows the server's (api/app/domains/sync/
// service.py, "dsnake" in either port id) and also accepts slink and a port whose connector or
// label says dSnake, the family api/app/domains/audio/dsnake.py FAMILY_CONNECTORS lists.
export function isDsnakeEdge(edge, nodesById) {
  if (!edge || edge.signal === 'link' || edge.attributes?.chain || edge.attributes?.channel_source) {
    return false;
  }
  const named = (device, portId) => {
    if (/dsnake|slink/i.test(portId || '')) return true;
    const port = (device?.ports || []).find((p) => p.id === portId);
    return /dsnake|slink/i.test(`${port?.connector || ''} ${port?.label || ''}`);
  };
  return (
    named(nodesById.get(edge.src_device_id), edge.src_port) ||
    named(nodesById.get(edge.dst_device_id), edge.dst_port)
  );
}

// Gear that has a place on the plan: not a virtual node (channel, list, universe ...) and not a plot
// element. A cable can only run between two of these.
const isGear = (node) => !!node && !VIRTUAL.has(node.kind) && node.kind !== 'plot_element';

// A plain device-to-device run: any other edge between two pieces of gear (a DMX or power run, a
// video or data cable, a connection drawn by hand). The chain hops and channel sources have their
// own cables, and link edges are plot-element bookkeeping, so none of those count.
export function isDeviceRunEdge(edge, nodesById) {
  if (!edge || edge.signal === 'link' || edge.attributes?.chain || edge.attributes?.channel_source) {
    return false;
  }
  return isGear(nodesById.get(edge.src_device_id)) && isGear(nodesById.get(edge.dst_device_id));
}

// An edge a routed cable stands for. Its straight line is never drawn: the cable replaces it, and is
// hidden with Show cables off. Edges to a virtual node have no place on the plan and no cable.
export function isCableEdge(edge, nodesById) {
  return (
    !!(edge.attributes?.chain || edge.attributes?.channel_source) ||
    isDeviceRunEdge(edge, nodesById)
  );
}

export function legacyViewFromGraph(devices, edges) {
  const nodes = new Map(devices.map((d) => [d.id, d]));
  const chainEdges = new Map();
  for (const edge of edges) {
    const attrs = edge.attributes || {};
    if (edge.signal === 'link' || !attrs.chain) continue;
    if (!chainEdges.has(attrs.chain)) chainEdges.set(attrs.chain, []);
    chainEdges.get(attrs.chain).push(edge);
  }
  const deviceId = (graphId) => legacyId(nodes.get(graphId));

  const audioPoints = (node) =>
    (chainEdges.get(node.id) || [])
      .filter((e) => !e.attributes.first_point)
      .map((e) => ({
        id: e.attributes.point_id,
        // Channel patch points label each edge's upstream device; output and video points label
        // the downstream device because those chains run from their source/list toward the gear.
        device_id: deviceId(node.kind === 'channel' ? e.src_device_id : e.dst_device_id),
        connector: e.attributes.connector || '',
        parent_id: e.attributes.parent_id || null,
        position: e.attributes.position,
      }))
      .sort(byPosition);

  const outputPoints = (bus) => {
    const points = audioPoints(bus);
    for (const e of chainEdges.get(bus.id) || []) {
      const first = e.attributes.first_point;
      if (first) {
        points.push({
          id: first.point_id,
          device_id: deviceId(e.src_device_id),
          connector: first.connector || '',
          parent_id: null,
          position: first.position,
        });
      }
    }
    return points.sort(byPosition);
  };

  const lists = devices
    .filter((d) => d.kind === 'channel_list')
    .sort(byPosition)
    .map((container) => {
      const members = (kind) =>
        devices.filter((d) => d.kind === kind && d.attributes?.list_id === container.id);
      return {
        id: legacyId(container),
        name: container.name,
        channels: members('channel')
          .map((ch) => ({
            id: legacyId(ch),
            channel_number: ch.attributes.channel_number,
            source_label: ch.name,
            patch_points: audioPoints(ch),
          }))
          .sort((a, b) => a.channel_number - b.channel_number),
        outputs: members('output')
          .sort(byPosition)
          .map((bus) => ({ id: legacyId(bus), name: bus.name, points: outputPoints(bus) })),
      };
    });

  const videoPoints = (node) => audioPoints(node);
  const videoOutputPoints = (dest) => {
    const points = new Map();
    const implied = [];
    for (const e of chainEdges.get(dest.id) || []) {
      const attrs = e.attributes;
      points.set(attrs.point_id, {
        id: attrs.point_id,
        device_id: deviceId(e.dst_device_id),
        connector: attrs.connector || '',
        parent_id: attrs.parent_id || null,
        position: attrs.position,
      });
      if (attrs.parent_id) {
        implied.push({
          id: attrs.parent_id,
          device_id: deviceId(e.src_device_id),
          connector: '',
          parent_id: null,
          position: (attrs.position || 0) - 1,
        });
      }
    }
    for (const point of implied) if (!points.has(point.id)) points.set(point.id, point);
    return [...points.values()].sort(byPosition);
  };

  const videoGroups = new Map();
  for (const d of devices) {
    if (d.kind !== 'video_input' && d.kind !== 'video_destination') continue;
    const id = d.attributes?.list_id;
    if (!videoGroups.has(id)) videoGroups.set(id, { id, inputs: [], outputs: [] });
    const group = videoGroups.get(id);
    if (d.kind === 'video_input') {
      group.inputs.push({
        id: legacyId(d),
        input_number: d.attributes.input_number,
        source_label: d.attributes.source_label || '',
        patch_points: videoPoints(d),
      });
    } else {
      group.outputs.push({
        id: legacyId(d),
        output_number: d.attributes.output_number,
        name: d.attributes.name || '',
        patch_points: videoOutputPoints(d),
      });
    }
  }
  const videoLists = [...videoGroups.values()].map((g) => ({
    ...g,
    inputs: g.inputs.sort((a, b) => a.input_number - b.input_number),
    outputs: g.outputs.sort((a, b) => a.output_number - b.output_number),
  }));

  const elements = elementsFromGraph(devices, edges);
  // Gear placed on the workspace map without a plot element stands for itself: cables run to its
  // box (a pseudo element linked to the device), so they can be routed from the new map too.
  const represented = new Set(elements.map((e) => e.linked_device_id).filter(Boolean));
  for (const node of devices) {
    if (VIRTUAL.has(node.kind) || node.kind === 'plot_element') continue;
    if (node.canvas_x_cm == null || node.canvas_y_cm == null || represented.has(legacyId(node))) continue;
    elements.push({
      id: `gear:${node.id}`,
      element_type: 'gear',
      label: node.name,
      position_x: node.canvas_x_cm,
      position_y: node.canvas_y_cm,
      rotation: node.canvas_rotation || 0,
      // the size the canvas draws it at (its own, else its gear preset's), or a cable would end at
      // the centre of a different box than the one on screen
      width_cm: node.attributes?.width_cm || defaultBoxCm(node).w,
      depth_cm: node.attributes?.depth_cm || defaultBoxCm(node).h,
      linked_device_id: legacyId(node),
    });
  }

  // Device-to-device runs (dSnake, DMX, power, video, hand-drawn) are cables of their own. The key
  // carries the edge id, so a saved route or a hidden flag stays with the link.
  const dsnakeLinks = edges
    .filter((e) => isDeviceRunEdge(e, nodes))
    .map((e) => ({
      id: e.id,
      kind: isDsnakeEdge(e, nodes) ? 'dsnake' : 'run',
      signal: isDsnakeEdge(e, nodes) ? 'audio' : e.signal,
      fromDeviceId: legacyId(nodes.get(e.src_device_id)),
      toDeviceId: legacyId(nodes.get(e.dst_device_id)),
      label: `${nodes.get(e.src_device_id)?.name || '?'} → ${nodes.get(e.dst_device_id)?.name || '?'}`,
    }));

  // A gear device feeding a channel (a mic on the plan, a wireless receiver) is a cable of its own:
  // its edge runs from the source to the chain's first hop and has no chain attributes. It is
  // skipped in deriveCables when a plot element is linked to the channel, which already draws it.
  const channelNode = (graphId) => nodes.get(graphId);
  for (const e of edges) {
    if (e.signal === 'link' || !e.attributes?.channel_source) continue;
    const channel = channelNode(e.attributes.channel_id);
    if (!channel) continue;
    const label = `Ch ${channel.attributes?.channel_number ?? ''}${channel.name ? ` ${channel.name}` : ''}`.trim();
    dsnakeLinks.push({
      id: e.id,
      kind: 'source',
      signal: 'audio',
      channelId: legacyId(channel),
      fromDeviceId: legacyId(nodes.get(e.src_device_id)),
      toDeviceId: legacyId(nodes.get(e.dst_device_id)),
      label,
    });
  }

  const plain = devices
    .filter((d) => d.kind !== 'plot_element' && d.kind !== 'channel_list')
    .map((d) => ({ id: legacyId(d), name: d.name }));

  return { lists, videoLists, elements, devices: plain, dsnakeLinks };
}

const NODE_ATTRIBUTES = [
  'element_type',
  'width_cm',
  'depth_cm',
  'image_url',
  // preset instance: which built-in preset, and the per-item overrides (never changes the preset)
  'preset_id',
  'directional',
  'color',
  'scale',
  'stack_order',
  'coverage_angle_h',
  'coverage_distance_m',
  'mount_height_cm',
  'tilt_deg',
  'coverage_angle_v',
  'sensitivity_db',
  'rated_power_w',
  'focal_mm',
  'power_connector',
];
const CANVAS = { position_x: 'canvas_x_cm', position_y: 'canvas_y_cm', rotation: 'canvas_rotation' };
const LINKS = [
  'linked_channel_id',
  'linked_channel_ids',
  'linked_device_id',
  'linked_patch_point_id',
  'linked_output_point_id',
  'linked_video_input_id',
  'linked_lens_device_id',
  'power_node_id',
  'rigging_point_id',
];

// What an element edit changes on the node, and which of it is a link (set by legacy id).
export function splitElementChanges(payload) {
  const node = {};
  const attributes = {};
  const links = {};
  for (const [key, value] of Object.entries(payload)) {
    if (CANVAS[key]) node[CANVAS[key]] = value;
    else if (key === 'label') attributes.label = value ?? '';
    else if (NODE_ATTRIBUTES.includes(key)) attributes[key] = value;
    else if (LINKS.includes(key)) links[key] = value ?? null;
  }
  if (Object.keys(attributes).length) node.attributes = attributes;
  return { node, links };
}

export function buildCableRowsFromGraph({ devices, edges, plan, audience, stageOffset }) {
  return buildCableRows({ ...legacyViewFromGraph(devices, edges), plan, audience, stageOffset });
}
