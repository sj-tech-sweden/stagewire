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
