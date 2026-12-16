// Workspace helpers: channel and output chains, sources, stageboxes, network ports and patch summaries.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { isVirtual } from './core';

// The edge that feeds a universe node is its source, not one of its steps.
export const isUniverseSource = (node, edge) =>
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
export const FEED_SIGNALS = new Set(['audio', 'data']);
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
export function mixerForChannel(channel, devices) {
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
