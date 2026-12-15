// Rename / set a column on picked rows (issue #334). The rules and the naming live on the server
// (api/app/domains/audio/bulk_rows.py); these are the dialog's small helpers.

// The columns that can be set on several rows at once, by row kind, and how the value is edited.
// Mirrors bulk_rows.CHANNEL_FIELDS / BUS_FIELDS (a bus's mode and role are left out: they change
// the console's bus budget).
const CHANNEL = [
  { field: 'instrument_group', kind: 'choice' },
  { field: 'phantom_power', kind: 'bool' },
  { field: 'stand_type', kind: 'text' },
  { field: 'device', kind: 'text' },
  { field: 'input_type', kind: 'text' },
  { field: 'color_code', kind: 'text' },
  { field: 'tap_point', kind: 'choice' },
];
const BUS = [
  { field: 'color_code', kind: 'text' },
  { field: 'tap_point', kind: 'choice' },
  { field: 'connector', kind: 'text' },
];

export const bulkFields = (kind) => (kind === 'bus' ? BUS : CHANNEL);

// "L, R" or "L/R" -> ["L", "R"]; blanks dropped.
export const parseAlternate = (text) =>
  String(text || '')
    .split(/[,/]/)
    .map((s) => s.trim())
    .filter(Boolean);

// Toggle `id` in a picked set (a new Set, so a ref holding it updates).
export function togglePick(set, id) {
  const next = new Set(set);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}
