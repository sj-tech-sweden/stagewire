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

// The output that "matches" a chosen input on the same device: the same socket number on an output
// port that has it. A stagebox, splitter or patch panel passes In 7 to Out 7, so the chain editor
// proposes that output when an input is picked (the user can still change it). Ports with the same
// connector as the input win (XLR in 7 -> XLR out 7, not a Dante out); a port that works both ways
// is its own match. Returns { device_id, port_id, socket } or null when no output has that number.
export function matchingOutput(rows, inRef) {
  if (!inRef?.device_id || !inRef.port_id) return null;
  const socket = Number(inRef.socket) || 1;
  const inPort = socketRows(rows, inRef.device_id, 'in').find((p) => p.port_id === inRef.port_id);
  if (inPort?.direction === 'both') return { device_id: inRef.device_id, port_id: inRef.port_id, socket };
  const outs = socketRows(rows, inRef.device_id, 'out').filter((p) => p.count >= socket);
  if (!outs.length) return null;
  const connector = String(inPort?.connector || '').toLowerCase();
  const best = outs.find((p) => connector && String(p.connector || '').toLowerCase() === connector) || outs[0];
  return { device_id: inRef.device_id, port_id: best.port_id, socket };
}

// The patch label a step gets from its chosen socket ("In 7", a bus hop "Out 3"), or the label it
// has when that one is the user's own text. A label is only replaced when it is empty or is itself
// such a generated label naming another number, so "Kick split" or "In 7 (riser)" stay as typed.
// `span` > 1 is a stereo / LCR pair: "Out 9-10".
export function socketLabel(current, word, socket, span = 1) {
  const label = String(current || '').trim();
  if (!socket) return label;
  const want = span > 1 ? `${word} ${socket}-${Number(socket) + span - 1}` : `${word} ${socket}`;
  const generated = /^(in|out)\s*\d+(\s*[-–]\s*\d+)?$/i.test(label);
  if (!label || (generated && label.replace(/\s*[-–]\s*/, '-').toLowerCase() !== want.toLowerCase())) return want;
  return label;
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
// shown as "taken" to it: re-picking your own socket is not a conflict. Callers pass either the graph
// node id (chain editors, inspector) or the API's public id; for an imported node those differ, so
// both of the occupant's ids are compared.
export const ownedBy = (row, ownerId) =>
  !!ownerId && (row?.occupants || []).some((o) => o.id === ownerId || o.node_id === ownerId);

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

// --- the inspector's patch section ------------------------------------------------------------

// The channels and buses a patch between these devices can belong to ("For"): those whose chain
// already passes through one of them, or (a channel) whose own source is one of them (`bySource`).
// Channels in number order, then buses by name. The patch is written into the chosen chain; with
// none it is a plain cable.
export function patchOwners(devices, deviceIds) {
  const ids = new Set((deviceIds || []).filter(Boolean).map(String));
  const fedBy = (d) =>
    d.kind === 'channel' &&
    [d.attributes?.source_device_id, d.attributes?.receiver_id].some((x) => x && ids.has(String(x)));
  const touches = (d) => (d.attributes?.points || []).some((p) => ids.has(String(p.device_id))) || fedBy(d);
  const channels = (devices || [])
    .filter((d) => d.kind === 'channel' && touches(d))
    .sort((a, b) => (a.attributes?.channel_number ?? 0) - (b.attributes?.channel_number ?? 0))
    .map((d) => {
      const n = d.attributes?.channel_number;
      return {
        kind: 'channel',
        id: d.id,
        label: `${n != null ? `Ch ${n} ` : ''}${d.name || ''}`.trim(),
        bySource: fedBy(d),
      };
    });
  const buses = (devices || [])
    .filter((d) => d.kind === 'output' && touches(d))
    .sort((a, b) => String(a.name).localeCompare(String(b.name)))
    .map((d) => ({ kind: 'output', id: d.id, label: d.name || '', bySource: false }));
  return [...channels, ...buses];
}

// The owner "For" can pre-fill: the one channel fed by one of the devices (a mic belongs to one
// channel, however many chains already pass the stagebox), else the only candidate; null when the
// choice is the user's.
export function obviousOwner(owners) {
  const fed = (owners || []).filter((o) => o.bySource);
  if (fed.length === 1) return fed[0];
  return fed.length === 0 && owners?.length === 1 ? owners[0] : null;
}

// An edge the sync draws from a chain (it is redrawn from the chain, so removing it means freeing
// the socket in the chain, not deleting the row).
export const isDerivedEdge = (e) => !!(e?.attributes?.legacy_ref || e?.attributes?.chain);

// The device's connections in the direction the signal travels (issue #263, section 8): what comes
// *into* it first, then what goes *out* of it, each written "from → to" with the socket on each end
// ("AR2412 XLR out 5 → AB168 XLR in 9"). `portLabel(device, portId, socket)` names a port.
export function connectionRows(edges, device, devicesById, portLabel) {
  const id = device?.id;
  if (!id) return [];
  const rows = [];
  for (const e of edges || []) {
    if (e.src_device_id !== id && e.dst_device_id !== id) continue;
    const src = e.src_device_id === id ? device : devicesById.get(e.src_device_id);
    const dst = e.dst_device_id === id ? device : devicesById.get(e.dst_device_id);
    const srcSocket = e.attributes?.src_socket || null;
    const dstSocket = e.attributes?.dst_socket || null;
    const into = e.dst_device_id === id;
    rows.push({
      id: e.id,
      signal: e.signal,
      direction: into ? 'in' : 'out',
      fromName: src?.name || e.src_device_id,
      fromPort: portLabel(src, e.src_port, srcSocket),
      toName: dst?.name || e.dst_device_id,
      toPort: portLabel(dst, e.dst_port, dstSocket),
      patchLabel: e.attributes?.patch_label || '',
      connector: e.attributes?.connector || '',
      derived: isDerivedEdge(e),
      // this device's own end, which is what "remove" frees for a chain-drawn connection; scoped
      // to the chain it belongs to, so a split input's other strips keep the socket
      mine: {
        device_id: id,
        port_id: into ? e.dst_port : e.src_port,
        socket: into ? dstSocket : srcSocket,
        owner_id: e.attributes?.chain || null,
      },
    });
  }
  const order = { in: 0, out: 1 };
  return rows
    .map((r, i) => ({ r, i }))
    .sort((a, b) => order[a.r.direction] - order[b.r.direction] || a.i - b.i)
    .map(({ r }) => r);
}

// Port usage counted in sockets (used / count per port), for PortUsage when socket rows are known.
export function socketUsage(device, sockets) {
  return socketRows(sockets, device?.id, 'in')
    .concat(socketRows(sockets, device?.id, 'out').filter((p) => p.direction === 'out'))
    .map((p) => ({ id: p.port_id, direction: p.direction, connector: p.connector || p.label, capacity: p.count, used: p.used }));
}

// The graph routes of a job, or of a venue's base rig (`scope` 'venue'): the venue rig has the same
// socket list and patch routes under /venues/:id/graph (issue #267).
export const graphBase = (id, scope = 'job') => `/${scope === 'venue' ? 'venues' : 'jobs'}/${id}/graph`;
