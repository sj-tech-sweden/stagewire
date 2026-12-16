// Rename / set a column on picked rows (issue #334). The rules and the naming live on the server
// (api/app/domains/audio/bulk_rows.py); these are the dialog's small helpers.

// The columns that can be set on several rows at once, by row kind, and how the value is edited:
// with the same picker as one row in the channel table (#334 follow-up), so the choices match.
//   choice  a select (group, type, tap point)   bool    a toggle (48V)
//   colour  the preset swatches and the colour picker
//   stand   the Stockwire stand picker; sent as the server's `stand` column (product and name)
//   source  the mic / device picker; one device per channel is made and linked by the editor
//           (the same as picking it on each row), so it never goes to the bulk route
//   text    free text (a bus connector)
// Mirrors bulk_rows.CHANNEL_FIELDS / BUS_FIELDS (a bus's mode and role are left out: they change
// the console's bus budget).
const CHANNEL = [
  { field: 'instrument_group', kind: 'choice' },
  { field: 'phantom_power', kind: 'bool' },
  { field: 'stand', kind: 'stand' },
  { field: 'device', kind: 'source' },
  { field: 'input_type', kind: 'choice' },
  { field: 'color_code', kind: 'colour' },
  { field: 'tap_point', kind: 'choice' },
];
const BUS = [
  { field: 'color_code', kind: 'colour' },
  { field: 'tap_point', kind: 'choice' },
  { field: 'connector', kind: 'text' },
];

// A channel's input types, the same list the Type column offers.
export const INPUT_TYPES = ['microphone', 'di', 'wireless', 'fxReturn'];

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
