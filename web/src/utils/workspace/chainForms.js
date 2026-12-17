// Workspace helpers: video lists and the chain editor forms.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { isUniverseSource } from './chains';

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
