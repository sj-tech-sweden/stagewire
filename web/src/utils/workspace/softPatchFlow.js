// Workspace helpers: the soft patch in the signal flow and the channel flow tree.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { chainForm } from './chainForms';
import { FEED_SIGNALS, mixerForChannel, portLabelOf } from './chains';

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
export function stepPortLabel(device, portId, socket) {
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
