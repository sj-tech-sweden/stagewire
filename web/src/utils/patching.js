// The one patching model on the client (issue #263): what the socket picker shows and how a taken
// socket is handled, the same in the inspector, the chain editor and the soft patch grid.
//
// The server answers GET /jobs/:id/graph/sockets with one row per physical socket:
//   { device_id, device_name, port_id, label, connector, direction, signal, socket, sockets,
//     occupants: [{ kind, id, label, slot, direction, via, partner }], shared }
// and refuses a patch onto a taken socket with
//   409 { detail: { code: 'socket_in_use', message, sockets: [{ socket, label, occupant }] } }
// which every write path accepts again with `move` (body field on /graph/patch, `?move=true` on the
// soft patch and chain PUTs) to free the occupant first.

// 'in' also offers ports that work both ways ('both'), as does 'out'.
const sides = (direction) => (direction === 'out' ? ['out', 'both'] : ['in', 'both']);

// The devices that have sockets on that side, by name: the picker's first select.
export function socketDevices(rows, direction) {
  const want = sides(direction);
  const byId = new Map();
  for (const r of rows || []) {
    if (!want.includes(r.direction) || byId.has(r.device_id)) continue;
    byId.set(r.device_id, { id: r.device_id, name: r.device_name || r.device_id });
  }
  return [...byId.values()].sort((a, b) => a.name.localeCompare(b.name));
}

// One device's ports on that side, each with its sockets in order and how many are in use:
//   [{ device_id, port_id, label, connector, direction, count, used, sockets: [row + { taken }] }]
export function socketRows(rows, deviceId, direction) {
  const want = sides(direction);
  const ports = new Map();
  for (const r of rows || []) {
    if (r.device_id !== deviceId || !want.includes(r.direction)) continue;
    if (!ports.has(r.port_id)) {
      ports.set(r.port_id, {
        device_id: r.device_id,
        device_name: r.device_name,
        port_id: r.port_id,
        label: r.label || r.port_id,
        connector: r.connector || null,
        direction: r.direction,
        count: Number(r.sockets) || 1,
        used: 0,
        sockets: [],
      });
    }
    const port = ports.get(r.port_id);
    const taken = (r.occupants || []).length > 0;
    if (taken) port.used += 1;
    port.sockets.push({ ...r, taken });
  }
  for (const port of ports.values()) port.sockets.sort((a, b) => a.socket - b.socket);
  return [...ports.values()];
}

// Who holds a socket, for a grid cell or a dialog: "Ch 5 Kick", "Mon 1", "AR2412 → Amp".
export function occupantLabel(occupant) {
  return String(occupant?.label || '').trim() || '?';
}

// All holders of a socket in one line ("Ch 1 Kick, Ch 9 Kick Mon" for a split source).
export const occupantsText = (row) => (row?.occupants || []).map(occupantLabel).join(', ');

// "AR2412 · XLR in 3" (a port with one socket: no number).
export function socketText(port, socket) {
  const name = port?.device_name ? `${port.device_name} · ` : '';
  const many = (Number(port?.count ?? port?.sockets) || 1) > 1;
  return `${name}${port?.label || port?.port_id || ''}${many && socket ? ` ${socket}` : ''}`;
}

// The reference a write takes: { device_id, port_id, socket }.
export const refOf = (row) => (row ? { device_id: row.device_id, port_id: row.port_id, socket: row.socket ?? null } : null);

export const sameSocket = (a, b) =>
  !!a && !!b && a.device_id === b.device_id && a.port_id === b.port_id && (a.socket || 1) === (b.socket || 1);

// Is the occupant the thing being patched itself (its own soft patch, its own chain)? Those are not
// shown as "taken" to it: re-picking your own socket is not a conflict.
export const ownedBy = (row, ownerId) => !!ownerId && (row?.occupants || []).some((o) => o.id === ownerId);

// Sockets matching a search: the number ("12") or part of a holder's name ("kick").
export function filterSockets(sockets, query) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return sockets || [];
  return (sockets || []).filter(
    (s) => String(s.socket) === q || (s.occupants || []).some((o) => occupantLabel(o).toLowerCase().includes(q)),
  );
}

// The structured 409 of a taken socket, or null for any other error.
export function patchConflict(err) {
  const detail = err?.response?.data?.detail;
  if (err?.response?.status !== 409 || detail?.code !== 'socket_in_use') return null;
  const sockets = Array.isArray(detail.sockets) ? detail.sockets : [];
  return {
    message: detail.message || '',
    sockets,
    // the names to put in the question, each once ("Ch 5 Kick", "Mon 1")
    holders: [...new Set(sockets.map((s) => occupantLabel(s.occupant)))],
    places: [...new Set(sockets.map((s) => s.label).filter(Boolean))],
  };
}

// Run a write; on a taken socket ask `confirm(conflict)` and, if the user agrees, run it again with
// move. Resolves to the write's result, or to `{ cancelled: true }` when the user said no. Any other
// error is thrown as it came.
export async function retryWithMove(run, confirm) {
  try {
    return await run(false);
  } catch (err) {
    const conflict = patchConflict(err);
    if (!conflict) throw err;
    if (!(await confirm(conflict))) return { cancelled: true };
    return run(true);
  }
}

export const isCancelled = (result) => !!result && result.cancelled === true;
