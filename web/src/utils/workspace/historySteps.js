// Workspace helpers: history step names.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { softFieldInfo } from './softPatchGrid';

// --- history step names -----------------------------------------------------------------------------
// The server sends `action` (the route's function name: "update_channel"). It is translated through
// `history.actions.<action>`; unknown ones are composed from `history.verbs.<verb>` +
// `history.nouns.<noun>` (split at the first underscore); the English `label` is the last resort.
// `tr` = { has(key), t(key) } so the helper stays free of vue-i18n.
export function historyStepLabel(entry, tr) {
  const action = String(entry?.action || '');
  if (action && tr.has(`history.actions.${action}`)) return tr.t(`history.actions.${action}`);
  const i = action.indexOf('_');
  const verb = i > 0 ? action.slice(0, i) : action;
  const noun = i > 0 ? action.slice(i + 1) : '';
  if (verb && tr.has(`history.verbs.${verb}`)) {
    const v = tr.t(`history.verbs.${verb}`);
    if (!noun) return v;
    if (tr.has(`history.nouns.${noun}`)) return `${v} ${tr.t(`history.nouns.${noun}`)}`;
  }
  return entry?.label || action.replace(/_/g, ' ');
}

// Body of PUT .../soft-patch/bulk that clears the sockets of the given channels / buses.
export function bulkClearBody(field, ids) {
  const info = softFieldInfo(field);
  return { field, assignments: ids.map((id) => ({ [info.idKey]: id, ref: null })) };
}

// Sockets of one OUTPUT port with whoever holds each: a channel's direct out or a bus (a socket
// carries one or the other). `ownerKind` says which, `ownerLabel` is what the grid prints ("Ch 3",
// "Mix 2"); the input side uses portSockets.
// `names` ({channels, buses}: id -> name) fills `ownerName`, the routed strip's name for the grid; a
// stereo bus's socket also says which half it carries ("Main L").
export function portSocketsOut(sockets, devicePort, channelNumbers, busNumbers, { ch = 'Ch', mix = 'Mix', names = null } = {}) {
  if (!devicePort) return [];
  return (sockets || [])
    .filter((x) => x.device_id === devicePort.device_id && x.port_id === devicePort.port_id)
    .sort((a, b) => a.socket - b.socket)
    .map((x) => {
      const channelId = x.direct_out_channel_id || null;
      const busId = x.out_socket_bus_id || null;
      const owner = channelId || busId;
      const ownerKind = channelId ? 'channel' : busId ? 'bus' : null;
      const num = channelId ? channelNumbers?.get(channelId) : busId ? busNumbers?.get(busId) : null;
      const name = String((channelId ? names?.channels?.get(channelId) : busId ? names?.buses?.get(busId) : '') || '').trim();
      const side = channelId ? x.direct_out_side || '' : busId ? x.out_socket_side || '' : '';
      return {
        ...x,
        owner,
        ownerKind,
        ownerNumber: num ?? null,
        ownerLabel: owner ? `${channelId ? ch : mix} ${num ?? '?'}` : '',
        ownerName: name ? (side ? `${name} ${side}` : name) : '',
      };
    });
}

// The first free socket of a port at or after `from` (1 when none is free, so the field is never empty).
export function firstFreeSocket(socketRows, from = 1) {
  return socketRows.find((s) => s.socket >= from && !s.owner)?.socket ?? 1;
}

// Rows [start, end) of a long list for the paged socket grid (page is 1-based).
export const pageOf = (rows, page, size = 64) => rows.slice((page - 1) * size, page * size);

// What the expansion editor sends: drop empty cards and keep only the fields the API takes.
export function expansionPayload(cards) {
  return (cards || [])
    .map((c) => ({
      protocol: String(c.protocol || '').trim().toLowerCase(),
      channels_in: Math.max(0, Number(c.channels_in) || 0),
      channels_out: Math.max(0, Number(c.channels_out) || 0),
    }))
    .filter((c) => c.protocol && (c.channels_in || c.channels_out));
}

// Largest channel count a port allows on one side (side-specific limit, else the total), or null.
export function expansionLimit(port, side) {
  const specific = side === 'in' ? port?.max_channels_in : port?.max_channels_out;
  return specific ?? port?.max_channels ?? null;
}

// Expansion ports as the manual profile form edits them, and back (numbers or null, never '').
export const expansionFormRows = (ports) =>
  (ports || []).map((p) => ({
    protocol: p.protocol || '',
    slots: p.slots ?? null,
    max_channels: p.max_channels ?? null,
    max_channels_in: p.max_channels_in ?? null,
    max_channels_out: p.max_channels_out ?? null,
  }));
export function expansionFromForm(rows) {
  const n = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Math.max(0, Number(v)));
  return (rows || [])
    .filter((r) => String(r.protocol || '').trim())
    .map((r) => ({
      protocol: String(r.protocol).trim().toLowerCase(),
      slots: n(r.slots),
      max_channels: n(r.max_channels),
      max_channels_in: n(r.max_channels_in),
      max_channels_out: n(r.max_channels_out),
    }));
}

// Icon and class suffix of a fader strip kind (input, fx return, mix, fx send, dca, empty).
export const STRIP_KIND_ICON = {
  input: 'mic',
  fx: 'graphic_eq',
  mix: 'call_split',
  fxsend: 'north_east',
  dca: 'workspaces',
  empty: 'crop_square',
};
export const stripKindIcon = (kind) => STRIP_KIND_ICON[kind] || 'help_outline';
