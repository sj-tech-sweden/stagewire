// Workspace helpers: bus endpoints (stereo buses, several outputs per bus).
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// --- bus endpoints (stereo buses, several outputs per bus) -----------------------------------------
// A bus leaves from one or more endpoints; one endpoint is 1 socket (mono), 2 adjacent sockets (stereo
// L, R) or 3 (LCR). The server claims the following sockets when it is given only the first one.
export const BUS_WIDTH = { mono: 1, stereo: 2, lcr: 3 };
// "L 9, R 10" for `span` sockets from `first` (stereo L R, LCR L C R); '' for one socket.
export function pairSidesText(first, span) {
  const sides = SIDES[span];
  if (!sides || span < 2) return '';
  return sides.map((side, i) => `${side} ${Number(first) + i}`).join(', ');
}
export const busWidth = (mode) => BUS_WIDTH[mode] || 1;
export const SIDES = { 1: [''], 2: ['L', 'R'], 3: ['L', 'C', 'R'] };

// "3–4" for adjacent sockets, "3 / 7" otherwise.
export function socketRunText(sockets) {
  const nums = [...(sockets || [])].map(Number);
  if (!nums.length) return '';
  const sorted = [...nums].sort((a, b) => a - b);
  const adjacent = sorted.every((n, i) => i === 0 || n === sorted[i - 1] + 1);
  if (nums.length === 1) return String(nums[0]);
  return adjacent ? `${sorted[0]}–${sorted.at(-1)}` : nums.join(' / ');
}

// One endpoint as a chip label: "AR2412 · Out 3–4" ("Out" keeps the port's direction word).
export function endpointLabel(endpoint, deviceNames, { out = 'Out' } = {}) {
  const refs = endpoint?.refs || [];
  if (!refs.length) return '';
  const name = deviceNames?.get(refs[0].device_id) || '?';
  return `${name} · ${out} ${socketRunText(refs.map((r) => r.socket))}`;
}

// "L 3, R 4" for a stereo endpoint, "3" for mono.
export function endpointSides(endpoint, mode) {
  const refs = endpoint?.refs || [];
  const sides = SIDES[Math.min(Math.max(refs.length, 1), 3)];
  if (busWidth(mode) === 1 && refs.length <= 1) return String(refs[0]?.socket ?? '');
  return refs.map((r, i) => `${sides[i] || ''} ${r.socket}`.trim()).join(', ');
}

// Endpoints that have fewer sockets than the bus's current mode needs (a mono bus switched to
// stereo after it was patched): [{endpoint, have, need}].
export function endpointShortages(bus) {
  const need = busWidth(bus?.mode);
  return (bus?.out_endpoints || [])
    // a one-sided (L or R only) endpoint is one socket by design, not a shortage
    .filter((e) => !e.side && (e.refs || []).length < need)
    .map((endpoint) => ({ endpoint, have: (endpoint.refs || []).length, need }));
}

// The run of sockets a tap on `socket` would claim for a bus of `width`: all must exist on the port,
// be free (or already this bus's own). Returns the socket rows, or null when it does not fit.
export function busRunAt(socketRows, socket, width, ownerId = null) {
  const bySocket = new Map((socketRows || []).map((r) => [r.socket, r]));
  const run = [];
  for (let i = 0; i < Math.max(1, width); i += 1) {
    const row = bySocket.get(socket + i);
    if (!row || (row.owner && row.owner !== ownerId)) return null;
    run.push(row);
  }
  return run;
}

// A plan row from the auto patch preview, in signal order (#263, section 8): an input socket feeds
// the strip ("In 12 → Ch 5"), a strip or bus feeds an output socket ("Ch 5 → Out 12", a stereo bus
// "Mix 2 → Out 3–4"). `input` is true for the dsp_source field; `inWord` / `outWord` are translated.
export function planRowText(row, prefix, { input = false, inWord = 'In', outWord = 'Out' } = {}) {
  const who = `${prefix} ${row.channel_number ?? ''}${row.name ? ` ${row.name}` : ''}`;
  const sockets = socketRunText(row.sockets?.length ? row.sockets : [row.socket]);
  const text = input ? `${inWord} ${sockets} → ${who}` : `${who} → ${outWord} ${sockets}`;
  return text.replace(/\s+/g, ' ').trim();
}
