// The columns of the channel list, and where each table's layout is kept. What a column can have, and how
// the widths are worked out, is in the shared package: @sj-tech-sweden/ui/vue/columns.js.

// Descriptors of the desktop channel table. `required` columns can never be hidden (without a number
// and a name a row cannot be told apart; without actions it cannot be opened or deleted).
export const CHANNEL_COLUMNS = [
  { name: 'number', min: 56, width: 64, grow: 0, required: true, defaultVisible: true },
  // ~16 characters of a channel name plus the input's own padding
  { name: 'name', min: 150, width: 180, grow: 3, required: true, defaultVisible: true },
  // the type select; wireless pack / frequency / group wrap below it inside the cell
  { name: 'input_type', min: 190, width: 220, grow: 1, required: false, defaultVisible: true },
  { name: 'device', min: 150, width: 200, grow: 1.5, required: false, defaultVisible: true },
  { name: 'stand_type', min: 130, width: 170, grow: 0, required: false, defaultVisible: true },
  { name: 'phantom_power', min: 64, width: 64, grow: 0, required: false, defaultVisible: true },
  { name: 'stereo', min: 72, width: 72, grow: 0, required: false, defaultVisible: true },
  // optional, hidden until chosen in the Columns menu
  { name: 'instrument_group', min: 120, width: 140, grow: 0, required: false, defaultVisible: false },
  // Visible by default: colours are pushed to Mixing Station, so engineers need to see/pick them.
  { name: 'color_code', min: 72, width: 80, grow: 0, required: false, defaultVisible: true },
  { name: 'tap_point', min: 90, width: 130, grow: 0, required: false, defaultVisible: true },
  { name: 'performer_name', min: 120, width: 160, grow: 1, required: false, defaultVisible: false },
  { name: 'notes', min: 110, width: 160, grow: 1, required: false, defaultVisible: true },
  // the patch cell is just the edit-chain and show-flow icons now, so keep it to their width
  { name: 'chain', min: 72, width: 96, grow: 0, required: false, defaultVisible: true },
  { name: 'actions', min: 96, width: 96, grow: 0, required: true, defaultVisible: true },
];

// The channel list was the first table and its layouts are already saved under `sw_channel_cols_v1_*`;
// that key stays, every other table is `sw_table_<tableId>_v1_<userId>`.
export const storageKey = (userId, tableId) =>
  tableId === 'channels'
    ? `sw_channel_cols_v1_${userId || 'anon'}`
    : `sw_table_${tableId}_v1_${userId || 'anon'}`;
