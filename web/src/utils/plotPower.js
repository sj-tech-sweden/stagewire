// The power layer of the stage plot (#382): the power tree of the Rigging & power tab drawn over
// the plot, so the crew doing load-in sees where each distro goes, what it feeds and whether
// anything is overloaded.
//
// Everything comes from what the page already has: the graph (power nodes are graph nodes, the
// feeds and plugged loads are `power` edges, see api graph/power_native.py) and the power tree's
// evaluation (GET /jobs/{id}/graph/rigging/summary, api rigging/power_tree.py), which gives each
// power node its status, keyed by the node's graph id. The canvas only draws what this returns; the
// same rules print the report's power layer (api reports/power_layer.py).

// One colour per power-tree status, the same meaning as the Rigging & power tab's badges.
export const POWER_STATUS_COLOR = {
  ok: '#43A047',
  warn: '#FB8C00',
  over: '#E53935',
  unpowered: '#757575',
  unrated: '#90A4AE',
};

// A connector as a run label: "32A 3P" for anything with a rating, else its name or key.
export function connectorShort(key, connectors = []) {
  if (!key) return '';
  const spec = connectors.find((c) => c.key === key);
  if (spec?.amps) return `${spec.amps}A ${spec.phases || 1}P`;
  return spec?.label || key;
}

// The phase a feed puts the fed node on: the node's own phase for its primary feed, the merged
// feed's phase for an extra one (power_feeds, keyed by the edge's `power_feed`).
function feedPhase(fed, feedKey) {
  const a = fed?.attributes || {};
  if (feedKey === 'primary') return a.phase || null;
  return (a.power_feeds || []).find((f) => String(f.feed_id) === String(feedKey))?.phase || null;
}

/**
 * What the power layer draws.
 *
 * devices / edges: the graph store's rows. summary: the rigging summary (its nodes by graph id; a
 * summary keyed by the public power id, which a host keeps in attributes.power_id, works too).
 * connectors: GET /power-connectors.
 *
 * Returns
 * - nodes: Map host node id -> { status, percent, name } for every power node
 * - runs: feeds between two power nodes { id, src, dst, label, status } (status of the fed node)
 * - loads: a load plugged into a power node { id, src (the node), dst (the load), status }
 * - outletLinks: a node tied to a venue outlet { id, outletId, dst }
 */
export function powerOverlay({ devices = [], edges = [], summary = null, connectors = [] } = {}) {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const statusByPowerId = new Map((summary?.nodes || []).map((n) => [String(n.id), n]));
  const nodes = new Map();
  for (const d of devices) {
    const powerId = d.attributes?.power_id;
    if (!powerId) continue;
    // the graph summary keys a node by its host graph node, the legacy one by its public power id
    const evaluated = statusByPowerId.get(d.id) || statusByPowerId.get(String(powerId));
    nodes.set(d.id, {
      status: evaluated?.status || 'unpowered',
      percent: evaluated?.percent ?? null,
      name: evaluated?.name || d.attributes?.power_name || d.name || '',
    });
  }
  const runs = [];
  const loads = [];
  for (const e of edges) {
    if (e.signal !== 'power' || !nodes.has(e.src_device_id)) continue;
    const feedKey = e.attributes?.power_feed;
    if (feedKey && nodes.has(e.dst_device_id)) {
      const phase = feedPhase(byId.get(e.dst_device_id), feedKey);
      const connector = connectorShort(e.attributes?.connector, connectors);
      runs.push({
        id: e.id,
        src: e.src_device_id,
        dst: e.dst_device_id,
        label: [connector, phase].filter(Boolean).join(' · '),
        status: nodes.get(e.dst_device_id).status,
      });
    } else if (!feedKey) {
      // a load on a node that is over (or close to) its rating is part of what overloads it, so it
      // takes the node's colour, as the summary's power_status does
      loads.push({ id: e.id, src: e.src_device_id, dst: e.dst_device_id, status: nodes.get(e.src_device_id).status });
    }
  }
  const outletLinks = [];
  for (const [id] of nodes) {
    const outletId = byId.get(id)?.attributes?.venue_outlet_id;
    if (outletId) outletLinks.push({ id: `outlet:${outletId}:${id}`, outletId: String(outletId), dst: id });
  }
  return { nodes, runs, loads, outletLinks };
}
