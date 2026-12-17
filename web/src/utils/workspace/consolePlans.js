// Workspace helpers: stereo pairs, mixer import plans and fader layouts.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { busChannelsFor } from './cableEnds';

// Stereo pairing links two neighbouring channels (odd/even) as the L and R of one source. The pair
// is stored on both rows (stereo + stereo_channel = the other's number) and the lower number is
// L. The label gets a " L"/" R" suffix on both rows; the suffix is stripped first so toggling or
// renumbering never stacks suffixes. The partner is created when it does not exist yet, with just
// its number and name: input type, connector, patch and socket are per leg (each is its own
// preamp, possibly on another stagebox). What the link binds is done by the server once linked:
// the secondary follows the primary's name (keeping its side: "Keys L" -> "Keys R"), colour,
// instrument group and +48V, so the secondary's 48V checkbox is read-only. Unpairing clears both
// rows but leaves the labels the user may have edited.
export const stripStereoSuffix = (label) => (label || '').replace(/\s+(L|R)$/, '');

export function stereoPairPlan(channel, channels, on) {
  const attrs = channel.attributes || {};
  const number = Number(attrs.channel_number);
  const partnerNumber = Number(attrs.stereo_channel) || (number % 2 === 0 ? number - 1 : number + 1);
  const partner =
    channels.find((c) => c.id !== channel.id && c.attributes?.channel_number === partnerNumber) || null;
  if (!on) {
    return {
      partner,
      main: { attributes: { stereo: false, stereo_channel: null } },
      partnerChanges: partner ? { attributes: { stereo: false, stereo_channel: null } } : null,
      partnerCreate: null,
    };
  }
  const lowerIsMain = number < partnerNumber;
  const base = stripStereoSuffix(channel.name) || `Input ${number}`;
  // Each leg is its own preamp: input type, connector and +48V are NOT copied to the partner.
  return {
    partner,
    partnerNumber,
    main: {
      name: `${base} ${lowerIsMain ? 'L' : 'R'}`,
      attributes: { stereo: true, stereo_channel: partnerNumber },
    },
    partnerChanges: partner
      ? {
          name: `${base} ${lowerIsMain ? 'R' : 'L'}`,
          attributes: { stereo: true, stereo_channel: number },
        }
      : null,
    partnerCreate: partner
      ? null
      : {
          channel_number: partnerNumber,
          source_label: `${base} ${lowerIsMain ? 'R' : 'L'}`,
          stereo: true,
          stereo_channel: number,
        },
  };
}

// The L/R badge of a stereo channel and whether its partner sits directly above or below it, for
// the link line between the two rows. A channel whose partner is gone reads as mono.
export function stereoView(channel, channels) {
  const attrs = channel.attributes || {};
  // The console link (job lists) is authoritative when present: primary = L, secondary = R.
  if (attrs.is_stereo_linked && attrs.stereo_partner_id) {
    const partner = channels.find((c) => c.id === attrs.stereo_partner_id || c.attributes?.legacy_id === attrs.stereo_partner_id);
    const isL = attrs.stereo_link_role === 'primary';
    const idx = channels.findIndex((c) => c.id === channel.id);
    return {
      linked: !!partner,
      isL,
      partner: partner?.attributes?.channel_number ?? attrs.stereo_channel,
      top: isL && channels[idx + 1]?.id === partner?.id,
      bottom: !isL && channels[idx - 1]?.id === partner?.id,
    };
  }
  if (!attrs.stereo || !attrs.stereo_channel) return { linked: false };
  const isL = attrs.channel_number < attrs.stereo_channel;
  const idx = channels.findIndex((c) => c.id === channel.id);
  const partner = channels.find((c) => c.attributes?.channel_number === attrs.stereo_channel);
  return {
    linked: !!partner,
    isL,
    partner: attrs.stereo_channel,
    top: isL && channels[idx + 1]?.id === partner?.id,
    bottom: !isL && channels[idx - 1]?.id === partner?.id,
  };
}

// The propose-mixer response as the dialog shows it: the list's need and one suggestion row per
// candidate console (the candidate's product_id is the row id the picker uses).
export const proposalFromResponse = (data) => ({
  need: data?.need || null,
  suggestions: (data?.candidates || []).map((c) => ({ ...c, id: c.product_id })),
});

// A mixer product's size from its Stockwire specs: the spec keys differ between categories (a
// console has inputs/outputs, a stagebox sb_inputs/sb_outputs), so both are read. null means the
// product does not say, and the user types it instead.
export function mixerSpecsOf(product) {
  const specs = product?.specs || {};
  return { inputs: specs.inputs ?? specs.sb_inputs ?? null, buses: specs.outputs ?? specs.sb_outputs ?? null };
}

// The empty inputs and outputs a list needs to match its mixer. It only ever adds: existing
// channels keep their numbers and outputs, so nothing a user filled in can be lost. A stereo bus
// is two mixer outputs (L and R), so buses are counted in output channels, not rows.
export function mixerSlotsToAdd(channels, outputs, wantInputs, wantBuses) {
  const top = channels.reduce((m, c) => Math.max(m, Number(c.attributes?.channel_number) || 0), 0);
  const missingInputs = Math.max(0, wantInputs - channels.length);
  const used = outputs.reduce((sum, o) => sum + (busChannelsFor(o.attributes?.mode).length || 1), 0);
  const missingBuses = Math.max(0, wantBuses - used);
  return {
    channels: Array.from({ length: missingInputs }, (_, i) => ({ channel_number: top + i + 1 })),
    outputs: Array.from({ length: missingBuses }, (_, i) => ({ name: `Out ${outputs.length + i + 1}`, mode: 'mono' })),
  };
}

// A console's native stereo input row: one stereo row with no partner (see nativeStereoPlan).
const isNativeStereo = (c) => !!c?.attributes?.stereo && !c?.attributes?.stereo_channel;

// What importing a Stockwire mixer adds to a list. `summary` is the console summary returned after
// the product's specs.mixer was read into the list's profile, or null when the product has none
// (then the old padding applies: empty inputs and empty mono outputs up to the flat counts). A
// bus-pool console gets empty inputs up to its DSP mono strips and NO pre-made buses: the pool is a
// budget the engineer spends (20 empty mono buses would burn 20 of a GLD-80's 30 slots before a
// single stereo IEM mix was made). A fixed-routing console (CQ-18T, Qu, ...) has no pool, so its
// buses are not a budget: they are the desk's fixed hardware and are all created, from
// profile.fixed_buses, and its native stereo inputs follow the mono strips (see fixedConsolePlan).
// `slots` is the pool size for the user message.
export function mixerImportPlan(channels, outputs, want, summary) {
  const profile = summary?.profile;
  if (!profile?.bus_pool) {
    if (profile && (profile.dsp_inputs?.mono || profile.dsp_inputs?.stereo || profile.fixed_buses)) {
      return { ...fixedConsolePlan(channels, outputs, want, profile), busPool: false, slots: null };
    }
    return { ...mixerSlotsToAdd(channels, outputs, want.inputs, want.buses), busPool: false, slots: null };
  }
  const mono = profile.dsp_inputs?.mono || 0;
  // With a mono count the padding fills the FREE numbers of the mono strips 1..mono only, up to
  // that many mono rows: a number past them is a native stereo input or no strip at all on the
  // desk, and a row already there (a stereo row, a channel 40 in a short list) is never
  // duplicated or pushed past. Without one, the old count-based padding applies.
  const add = mono
    ? { channels: monoPadding(channels, mono) }
    : mixerSlotsToAdd(channels, outputs, want.inputs, 0);
  // A bus-pool desk (GLD) also has native stereo inputs, numbered after the mono strips two
  // numbers each (GLD-80: ST 1 = 45/46, ST 2 = 47/48). Link maps 45 / 47 onto the console's
  // stereo input strips, so they are named like any other input.
  const stereo = nativeStereoToAdd(channels, mono, Number(profile.dsp_inputs?.stereo) || 0, add.channels);
  return {
    channels: [...add.channels, ...stereo.create],
    outputs: [],
    busPool: true,
    slots: profile.bus_pool.total_slots,
    stereoSkipped: stereo.blocked.length,
  };
}

// Empty mono rows for the free numbers in 1..mono, until the list holds `mono` mono rows.
function monoPadding(channels, mono) {
  const taken = new Set(channels.map((c) => Number(c.attributes?.channel_number)).filter(Boolean));
  let missing = mono - channels.filter((c) => !isNativeStereo(c)).length;
  const add = [];
  for (let n = 1; n <= mono && missing > 0; n += 1) {
    if (taken.has(n)) continue;
    add.push({ channel_number: n });
    missing -= 1;
  }
  return add;
}

// The native stereo input strips a list still lacks, for a mixer import (the whole plan: `create`
// is what the import adds, `blocked` what it had to skip). Only free numbers are
// used (see nativeStereoPlan): an import never moves or removes a row, so an input whose numbers
// are taken is left for the "Add stereo inputs" action, which can clear empty rows out of the way.
// `pending` are rows the same import is about to create (the mono padding), so they count as taken.
function nativeStereoToAdd(channels, mono, stereo, pending = []) {
  const taken = [...channels, ...pending.map((c) => ({ attributes: c }))];
  return nativeStereoPlan(taken, { dsp_inputs: { mono, stereo } });
}

// Where a console's native stereo inputs go in a channel list, and what is in the way.
//
// Each native stereo input takes TWO channel numbers right after the mono strips, as the desk
// labels it (GLD-80: 44 mono, ST 1 = 45/46, ST 2 = 47/48; CQ-18T: ST 1 = 17/18, ...), but stays
// ONE row: `stereo: true` with no `stereo_channel` partner, carrying the first number. The numbers
// are fixed: Link writes channel 45 onto ST 1's strip and 47 onto ST 2's whatever the row is
// (`ConsoleCaps.strip_index`), so a stereo row anywhere else is never named on the desk.
//
// Returns what to do for each input the list does not hold at its number yet:
// - `create`: a new row `{ channel_number, source_label: 'ST k', stereo: true }`;
// - `move`: an existing native stereo row at a wrong number (an older import put them after the
//   last channel), renumbered `{ id, from, to, label }` so its name and patch are kept;
// - `remove`: ids of EMPTY rows sitting on the input's two numbers (`isEmpty(row)` says which;
//   by default none is), deleted to make room (an older 48-mono GLD list padded 45..48);
// - `blocked`: `{ label, numbers, rows }` when a row that is not empty holds one of the numbers.
//   Nothing is changed for that input: the engineer moves those channels first.
export function nativeStereoPlan(channels, profile, isEmpty = () => false) {
  const mono = Number(profile?.dsp_inputs?.mono) || 0;
  const stereo = Number(profile?.dsp_inputs?.stereo) || 0;
  const plan = { create: [], move: [], remove: [], blocked: [] };
  if (stereo <= 0) return plan;
  const num = (c) => Number(c.attributes?.channel_number) || 0;
  const target = (k) => mono + 2 * k - 1;
  const isTarget = (n) => n > mono && (n - mono) % 2 === 1 && (n - mono + 1) / 2 <= stereo;

  const placed = new Map();
  for (const c of channels) {
    if (isNativeStereo(c) && isTarget(num(c)) && !placed.has(num(c))) placed.set(num(c), c);
  }
  const used = new Set(placed.values());
  const spare = channels
    .filter((c) => isNativeStereo(c) && !used.has(c))
    .sort((a, b) => num(a) - num(b));
  const removing = new Set();
  for (let k = 1; k <= stereo; k += 1) {
    const at = target(k);
    if (placed.has(at)) continue;
    // A spare stereo row already on this input's numbers is the one to move; else the lowest.
    const onSpot = spare.findIndex((c) => num(c) === at || num(c) === at + 1);
    const pick = onSpot >= 0 ? onSpot : 0;
    const candidate = spare[pick];
    const inTheWay = channels.filter(
      (c) => c !== candidate && !removing.has(c) && !used.has(c) && (num(c) === at || num(c) === at + 1),
    );
    const kept = inTheWay.filter((c) => !c.id || !isEmpty(c));
    if (kept.length) {
      plan.blocked.push({ label: `ST ${k}`, numbers: [at, at + 1], rows: kept });
      continue;
    }
    for (const c of inTheWay) {
      removing.add(c);
      plan.remove.push(c.id);
    }
    if (candidate) {
      spare.splice(pick, 1);
      used.add(candidate);
      plan.move.push({ id: candidate.id, from: num(candidate), to: at, label: `ST ${k}` });
    } else {
      plan.create.push({ channel_number: at, source_label: `ST ${k}`, stereo: true });
    }
  }
  return plan;
}

// Inputs and buses for a fixed-routing console, from its profile.
//
// Inputs: mono strips 1..dsp_inputs.mono, then one strip per native stereo input numbered after the
// mono ones, two numbers each (CQ-18T: 1-16 mono, 17/18 = "ST 1", 19/20 = "ST 2", ...). A native stereo input is a single strip that is
// already stereo, so it is created with `stereo: true` and no `stereo_channel` partner and never
// goes through the mono link rules (which cap the pair at dsp_inputs.mono). Missing strips are
// found by channel number, not by count, so re-running the import never duplicates or renumbers
// anything the engineer already has. The flat `want.inputs` is only used when the profile gives no
// mono count.
//
// Buses: every fixed bus the desk has (fixed_buses: aux mono/stereo, groups, matrix, main, FX
// sends), minus what the list already holds of each role. A stereo aux is one row, matching how
// fixed_buses counts it (aux_stereo is its own capacity, not two mono slots). When the profile has
// no fixed_buses the typed/flat bus count is used as before.
export function fixedConsolePlan(channels, outputs, want, profile) {
  const mono = Number(profile.dsp_inputs?.mono) || Number(want.inputs) || 0;
  const stereo = Number(profile.dsp_inputs?.stereo) || 0;
  const have = new Set(channels.map((c) => Number(c.attributes?.channel_number)).filter(Boolean));
  const add = [];
  for (let n = 1; n <= mono; n += 1) if (!have.has(n)) add.push({ channel_number: n });
  const native = nativeStereoToAdd(channels, mono, stereo, add);
  add.push(...native.create);
  const stereoSkipped = native.blocked.length;

  const fb = profile.fixed_buses;
  if (!fb) {
    return { channels: add, outputs: mixerSlotsToAdd(channels, outputs, 0, want.buses).outputs, stereoSkipped };
  }
  const wanted = [
    { role: 'aux', mode: 'mono', count: fb.aux_mono, label: 'Aux' },
    { role: 'aux', mode: 'stereo', count: fb.aux_stereo, label: 'Aux' },
    { role: 'group', mode: 'mono', count: fb.groups, label: 'Group' },
    { role: 'matrix', mode: 'mono', count: fb.matrix, label: 'Matrix' },
    { role: 'main', mode: 'stereo', count: fb.main, label: 'Main' },
    { role: 'fx_send', mode: 'mono', count: fb.fx_sends, label: 'FX Send' },
  ];
  const created = [];
  for (const spec of wanted) {
    const same = (o) =>
      (o.attributes?.role || 'aux') === spec.role &&
      (o.attributes?.mode === 'stereo' || o.attributes?.mode === 'lcr') === (spec.mode === 'stereo');
    const missing = Math.max(0, (Number(spec.count) || 0) - outputs.filter(same).length);
    // Names continue after the rows already there, across both aux modes, so "Aux 1..n" never repeats.
    const named = outputs.filter((o) => (o.attributes?.role || 'aux') === spec.role).length;
    const batched = created.filter((o) => o.role === spec.role).length;
    for (let i = 0; i < missing; i += 1) {
      const index = named + batched + i + 1;
      created.push({
        name: spec.count === 1 && spec.role === 'main' ? spec.label : `${spec.label} ${index}`,
        mode: spec.mode,
        role: spec.role,
      });
    }
  }
  return { channels: add, outputs: created, stereoSkipped };
}

// How much of each port of a device the graph's connections use. A port with a channel count
// (a stagebox's 32 XLR inputs) is used up channel by channel; any other port takes one connection
// per edge up to its max_connections (default 1), the same limits topology.py enforces when a
// connection is made. An "in" port counts the edges that end on it, an "out" port those that
// start there, and a "both" port either; the port id is what an edge names in src_port/dst_port.
export function portUsage(device, edges) {
  return (device?.ports || []).map((port) => {
    const mine = edges.filter(
      (e) =>
        (port.direction !== 'in' && e.src_device_id === device.id && e.src_port === port.id) ||
        (port.direction !== 'out' && e.dst_device_id === device.id && e.dst_port === port.id),
    );
    const byChannel = port.channels != null;
    return {
      id: port.id,
      direction: port.direction,
      connector: port.connector || '',
      capacity: byChannel ? Number(port.channels) : Number(port.max_connections || 1),
      used: byChannel ? mine.reduce((sum, e) => sum + Number(e.channels || 1), 0) : mine.length,
    };
  });
}

// Which value a device's weight or power really uses, for the hint under the field: the number
// from the linked Stockwire product, the one typed in here, or none. `source` is what the server's
// effective values report (stockwire | manual | null), so a value typed in the dialog is still
// shown as the Stockwire one until it is saved.
export function physicalHintKey(effective, valueKey, sourceKey) {
  const source = effective?.[sourceKey];
  if (source === 'stockwire') return { key: 'devices.stockwireInUse', value: effective[valueKey] };
  if (source === 'manual') return { key: 'devices.manualInUse' };
  return { key: 'devices.notSet' };
}

// Whether a device is used by nothing but one channel's source link, so replacing or clearing that
// source can remove it instead of leaving an orphan. Any connection of the device (a chain step, a
// plot link, power) or another node that names it as its source keeps it.
export function isOrphanedBySource(deviceId, channelId, devices, edges) {
  if (edges.some((e) => e.src_device_id === deviceId || e.dst_device_id === deviceId)) return false;
  return !devices.some((d) => d.id !== channelId && d.attributes?.source_device_id === deviceId);
}

// Fader layout draft: {"layer:bank:fader": stripId}. It is the WHOLE layout, not a set of pins on top
// of an automatic fill: a slot that is not in the draft is a blank fader and a strip that is in no
// slot is *unplaced* (it waits in the tray). The server's default fill is only a starting point
// (the map has `custom: false` until a layout is stored) and is laid out again only by "Auto fill"
// / "Place unplaced". A strip may sit on SEVERAL faders (an input on layers 1 and 3, a mix master
// on both banks): placements are simply slots that hold the same id. 'empty' is accepted from older
// saved layouts and means the same as an absent slot.
const holds = (draft, slot) => {
  const value = (draft || {})[slot];
  return !value || value === 'empty' ? null : value;
};

// Put `choice` on `slot`: a strip id (an extra placement; its other faders stay) or 'empty' / null
// (leave this fader blank). `_fader` is unused now (kept so older callers keep working).
export function applyFaderChoice(draft, slot, choice, _fader = null) {
  const next = { ...(draft || {}) };
  if (choice && choice !== 'empty') next[slot] = choice;
  else delete next[slot];
  return next;
}

// Every fader a strip sits on, in surface order: [{slot, layer, bank, fader}]. With a `draft` (while
// editing) that is the draft's own view; with `draft` null it is the saved map as the server sent it.
export function stripPlacements(draft, fader, stripId) {
  const out = [];
  for (const layer of fader?.layers || []) {
    for (const bank of layer.banks) {
      for (const cell of bank.strips) {
        const here = draft ? holds(draft, cell.slot) === stripId : cell.id === stripId;
        if (here) out.push({ slot: cell.slot, layer: layer.layer, bank: bank.label || bank.id, fader: cell.fader });
      }
    }
  }
  return out;
}

// Strips that sit on no fader (the tray's "unplaced"): `strips` is the map's strip list; hidden
// strips (built-in FX nobody set up) are not counted, they are offered separately.
export function unplacedStrips(draft, fader, strips = fader?.strips || []) {
  return strips.filter((st) => !st.hidden && stripPlacements(draft, fader, st.id).length === 0);
}

// Drag and drop on the fader map. `from` is {slot} (a cell was dragged) or {strip} (one was dragged
// from the strip tray). From the tray the strip is ADDED on `toSlot`; whatever sat there loses that
// placement (and is unplaced if it had no other). A dragged cell MOVES its strip (the displaced
// strip, if any, swaps into the fader it came from); with `copy` (Alt/Option or Ctrl/Cmd held) it is
// copied instead and stays put. Other placements of the strip are never touched. Dropping a cell on
// itself, or dragging a blank cell, changes nothing.
export function moveFaderStrip(draft, _fader, from, toSlot, { copy = false } = {}) {
  const stripId = from.slot ? holds(draft, from.slot) : from.strip;
  if (!stripId || from.slot === toSlot) return draft;
  const displaced = holds(draft, toSlot);
  if (displaced === stripId && !from.slot) return draft; // already there
  const next = applyFaderChoice(draft, toSlot, stripId);
  if (from.slot && !copy) {
    if (displaced && displaced !== stripId) next[from.slot] = displaced;
    else delete next[from.slot];
  }
  return next;
}

// Take one fader's placement away (the cell menu's "Remove from this fader"): that fader goes blank
// and the strip's other placements stay. The strip does not reappear anywhere else.
export function removeFaderPlacement(draft, _fader, slot) {
  if (!(slot in (draft || {}))) return draft;
  const next = { ...draft };
  delete next[slot];
  return next;
}

// Dropping on the tray: a dragged cell loses just its own placement; a strip dragged from the tray
// itself (a no-op drop) loses every placement it has.
export function unpinFaderStrip(draft, fader, from) {
  if (from.slot) return removeFaderPlacement(draft, fader, from.slot);
  if (!from.strip) return draft;
  return Object.fromEntries(Object.entries(draft || {}).filter(([, value]) => value !== from.strip));
}

// The draft a loaded fader map starts from: EVERY placed cell, whether the map is a stored layout
// or the live starting point. That is what makes the first edit a take-over: the whole starting
// point is stored with the edit, so nothing the engineer did not touch disappears.
export function faderDraftFromMap(fader) {
  const draft = {};
  for (const layer of fader?.layers || []) {
    for (const bank of layer.banks) {
      for (const cell of bank.strips) {
        if (cell.id) draft[cell.slot] = cell.id;
      }
    }
  }
  return draft;
}
