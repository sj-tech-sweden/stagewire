// Ripple patch preview (issue #331): the server's dry-run plan (POST .../ripple-patch with
// dry_run) turned into a table of rows × hops. The rules live on the server
// (api/app/domains/audio/ripple.py); this only lays the answer out.
//
// A plan is { rows: [{ id, label, fits, hops: [{ index, direction, device_id, port_id, device,
// port, socket, sockets }], gaps }], overflow: [{ label, missing, ... }], fits, taken: [{ socket:
// { device_id, port_id, socket }, label, occupant: { label } }] }. Every row steps the same sides
// in the same order, so the first row's hops are the columns.

const keyOf = (deviceId, portId, socket) => `${deviceId}:${portId}:${socket}`;

// The columns: one per stepped side, "SB1 · XLR3 in".
export function rippleColumns(plan) {
  const first = plan?.rows?.[0];
  return (first?.hops || []).map((hop, i) => ({
    key: `${hop.index}-${hop.direction}`,
    i,
    label: `${hop.device} · ${hop.port}`,
  }));
}

// The sockets someone else holds, keyed device:port:socket, with who holds them.
export function takenBySocket(plan) {
  const out = new Map();
  for (const t of plan?.taken || []) {
    const s = t.socket || {};
    const key = keyOf(s.device_id, s.port_id, s.socket);
    const holders = out.get(key) || [];
    if (t.occupant?.label && !holders.includes(t.occupant.label)) holders.push(t.occupant.label);
    out.set(key, holders);
  }
  return out;
}

// "3" or "3–4" (a stereo pair), and whether the cell needs a socket that is taken.
export function rippleCell(hop, taken) {
  if (!hop) return { text: '', taken: [] };
  const sockets = hop.sockets?.length ? hop.sockets : [hop.socket];
  const text = sockets.length > 1 ? `${sockets[0]}–${sockets[sockets.length - 1]}` : `${sockets[0]}`;
  const holders = [];
  for (const s of sockets) {
    for (const h of taken.get(keyOf(hop.device_id, hop.port_id, s)) || []) {
      if (!holders.includes(h)) holders.push(h);
    }
  }
  return { text, taken: holders };
}

// The rows of the table: each planned row with its cells in column order.
export function rippleTable(plan) {
  const taken = takenBySocket(plan);
  return (plan?.rows || []).map((row) => ({
    id: row.id,
    label: row.label,
    fits: !!row.fits,
    gaps: (row.gaps || []).length,
    cells: (row.hops || []).map((hop) => rippleCell(hop, taken)),
  }));
}

// The rows the user may pick as the last one: those after the template, in list order.
// `rows` are { id, label, number }; `template` is the row whose chain is copied.
export function rowsAfter(rows, template) {
  const from = Number(template?.number) || 0;
  return [...(rows || [])]
    .filter((r) => r.id !== template?.id && (Number(r.number) || 0) > from)
    .sort((a, b) => (Number(a.number) || 0) - (Number(b.number) || 0));
}

// After the add dialog made channels (#333): what to ripple-patch them from. `placed` is the place
// endpoint's answer ({ list_id, channels: [{ numbers }] }); every leg counts, also one that filled
// an empty row of a mixer import (`reused`): it is the item's channel now. The template is the
// nearest channel before them, in the same list, that has a chain: its patch steps on to the new
// channels. Never offered over a patch someone made: a placed channel that already has a chain is
// left out, and the offer stops at the first patched channel after the template (a later placed
// channel would step onto the sockets of the patched ones in between). Null when there is nothing
// to offer: no channel placed, or none patched before them to copy.
export function placedRipple(placed, devices, legacyIdOf) {
  if (!placed?.list_id) return null;
  const made = new Set();
  for (const c of placed.channels || []) {
    (c.numbers || []).forEach((n) => made.add(Number(n)));
  }
  if (!made.size) return null;
  const list = (devices || []).find(
    (d) => d.kind === 'channel_list' && (d.id === placed.list_id || legacyIdOf(d) === placed.list_id),
  );
  if (!list) return null;
  const channels = (devices || [])
    .filter((d) => d.kind === 'channel' && d.attributes?.list_id === list.id)
    .sort((a, b) => (a.attributes.channel_number || 0) - (b.attributes.channel_number || 0));
  const numberOf = (d) => Number(d.attributes.channel_number);
  const patched = (d) => (d.attributes.points || []).length > 0;
  const firstMade = channels.find((d) => made.has(numberOf(d)));
  if (!firstMade) return null;
  const template = channels.filter((d) => numberOf(d) < numberOf(firstMade) && patched(d)).pop();
  if (!template) return null;
  const rows = [];
  for (const d of channels.filter((c) => numberOf(c) > numberOf(template))) {
    if (patched(d)) break;
    if (made.has(numberOf(d))) rows.push(d);
  }
  if (!rows.length) return null;
  return { list, template, channels, rowIds: rows.map(legacyIdOf) };
}

// The devices a ripple runs out on, once each (a device runs out on its in and out side at once),
// for "Add another <device> and continue there" (#332): [{ device_id, device }].
export function similarOffers(overflow) {
  const seen = new Map();
  for (const o of overflow || []) {
    if (o?.device_id && !seen.has(o.device_id)) seen.set(o.device_id, { device_id: o.device_id, device: o.device || o.label });
  }
  return [...seen.values()];
}
