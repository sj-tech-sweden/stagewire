// Workspace helpers: the strip picker (DCA members, FX sends, auto patch).
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// --- strip picker (DCA members, FX sends, auto patch) -------------------------------------------
// A big console has 100+ strips, so a plain multi-select is unusable. These pure helpers back the
// StripPicker dialog: a number-range box ("1-16, 20, 24-32"), text/kind/group filters and a
// shift-click range.

// "1-16, 20; 24–32" -> [1..16, 20, 24..32] (sorted, unique). Junk tokens are skipped; a reversed
// range ("8-5") is read forwards; a range wider than `cap` is cut so a typo cannot hang the page.
export function parseNumberRanges(text, cap = 2000) {
  const out = new Set();
  for (const token of String(text || '').split(/[\s,;]+/)) {
    const m = token.match(/^(\d+)(?:[-–](\d+))?$/);
    if (!m) continue;
    let a = Number(m[1]);
    let b = m[2] == null ? a : Number(m[2]);
    if (a > b) [a, b] = [b, a];
    for (let n = a; n <= Math.min(b, a + cap); n += 1) out.add(n);
  }
  return [...out].sort((x, y) => x - y);
}

// The channel numbers an input strip stands for: "7" -> [7], a ganged pair "1-2" -> [1, 2]. Other
// kinds (FX, mixes, DCAs) have none, so a range never selects them.
export function stripChannelNumbers(item) {
  if (item?.kind !== 'input') return [];
  const m = String(item.number ?? '').match(/^(\d+)(?:-(\d+))?$/);
  if (!m) return [];
  return m[2] == null ? [Number(m[1])] : [Number(m[1]), Number(m[2])];
}

// Ids of the items a range string covers (inputs only, matched by channel number).
export function idsInRanges(items, text) {
  const wanted = new Set(parseNumberRanges(text));
  if (!wanted.size) return [];
  return (items || []).filter((i) => stripChannelNumbers(i).some((n) => wanted.has(n))).map((i) => i.id);
}

// Filter picker items by free text (label or number), kinds (empty = all) and instrument group.
export function filterStripItems(items, { query = '', kinds = [], group = '' } = {}) {
  const q = String(query || '').trim().toLowerCase();
  const kindSet = new Set(kinds || []);
  return (items || []).filter((i) => {
    if (kindSet.size && !kindSet.has(i.kind)) return false;
    if (group && i.group !== group) return false;
    if (!q) return true;
    return `${i.number ?? ''} ${i.label ?? ''}`.toLowerCase().includes(q);
  });
}

// Shift-click: every id between two clicked rows (inclusive) in the visible order.
export function rangeBetween(order, fromId, toId) {
  const a = order.indexOf(fromId);
  const b = order.indexOf(toId);
  if (a === -1 || b === -1) return toId == null ? [] : [toId];
  return order.slice(Math.min(a, b), Math.max(a, b) + 1);
}

// Selection edits that only touch the visible rows (so "all" under a filter selects what you see).
export const selectIds = (selected, ids) => [...new Set([...(selected || []), ...ids])];
export const deselectIds = (selected, ids) => (selected || []).filter((id) => !new Set(ids).has(id));
export function invertIds(selected, visibleIds) {
  const on = new Set(selected || []);
  const visible = new Set(visibleIds);
  return [...(selected || []).filter((id) => !visible.has(id)), ...visibleIds.filter((id) => !on.has(id))];
}

// A click on a selection row: a plain click toggles it, a shift-click toggles everything between the
// anchor (the last row clicked) and this one over the VISIBLE rows, to the state the clicked row is
// switching to. Returns the new selection and the new anchor.
export function toggleRowSelection(selected, { id, shift = false, ctrl = false, anchor = null, visibleIds = [] }) {
  const isOn = new Set(selected || []).has(id);
  if (shift && anchor != null && anchor !== id && visibleIds.includes(anchor) && visibleIds.includes(id)) {
    const span = rangeBetween(visibleIds, anchor, id);
    return { selected: isOn ? deselectIds(selected, span) : selectIds(selected, span), anchor: id };
  }
  // Ctrl/Cmd click toggles this row in and out of the selection, leaving the rest intact — the way to
  // add several non-adjacent rows (e.g. a handful of channels for auto patch) without losing the rest.
  if (ctrl) {
    return { selected: isOn ? deselectIds(selected, [id]) : selectIds(selected, [id]), anchor: id };
  }
  // A plain click switches to this row only, replacing the selection — clicking a bus or input should
  // move the patch focus to it, not accumulate. Use Ctrl/Cmd or Shift to build a multi-selection.
  return { selected: [id], anchor: id };
}

// Ids in channel-number order (what auto patch wants: the order is the order of the sockets).
export const orderByNumber = (ids, numbers) => [...(ids || [])].sort((a, b) => (numbers.get(a) ?? 0) - (numbers.get(b) ?? 0));

// The first `max` selected items for the collapsed chip row, and how many more there are.
export function summariseSelection(items, selected, max = 6) {
  const byId = new Map((items || []).map((i) => [i.id, i]));
  const rows = (selected || []).map((id) => byId.get(id)).filter(Boolean);
  return { shown: rows.slice(0, max), more: Math.max(0, rows.length - max), total: rows.length };
}
