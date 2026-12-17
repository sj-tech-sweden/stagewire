// Workspace helpers: the two ends of a cable in a flow diagram, bus flows and power inlets.
// Split out of utils/workspace.js (#378); import from '@/utils/workspace' (index.js).
// Relative, not '@/': e2e/unit specs import these files in plain Node, where the alias is unknown.
import { SIDES, socketRunText } from './busEndpoints';
import { POWER_INLETS, flowTree } from './patchDialogDevice';
import { stepPortLabel } from './softPatchFlow';

// --- the two ends of a cable in a flow diagram ------------------------------------------------
// One end, short enough for the gap between two boxes: "Out 9" / "In 2" when the port has a socket
// number, else the port's own name ("XLR3 out" on a mic). Empty when not known.
function socketEnd(word, label) {
  const text = String(label || '').trim();
  if (!text) return '';
  const number = text.match(/(\d+)$/);
  return number ? `${word} ${number[1]}` : text;
}
// A box listing several outputs ("Out 9, Out 11") cannot say which one a child's cable uses, so
// only a single output is a fallback when the child does not name its own (`from_port`).
export const singleOut = (out) => (out && !String(out).includes(',') ? out : '');
// "Out 9 → In 2": the output the cable leaves its parent by and the input it enters the child at
// (a soft-patched child's socket), "?" for an end that is not known, '' when neither is.
// The text under a cable's arrow: its connector and its patch label, except a label that is only a
// generated socket name ("In 2", "Out 9-10", "Out 9, Out 11"). The ends above the line already say
// where the cable goes, and an older generated label left behind after a socket change would
// contradict them ("Out 9 → In 1" over "In 2"). Typed text ("Kick split") is kept.
export function cableNote(child, withEnds) {
  const label = String(child?.patch_label || '').trim();
  const generated = /^((in|out)\s*\d+([-–]\d+)?)(\s*,\s*(in|out)\s*\d+([-–]\d+)?)*$/i.test(label);
  return [withEnds && generated ? '' : label, child?.connector].filter(Boolean).join(' · ');
}
export function cableEnds(fromPort, child) {
  const into = child?.soft_patch ? `${child.soft_patch.socket}` : child?.in_port;
  const ends = [socketEnd('Out', fromPort), socketEnd('In', into)];
  if (!ends[0] && !ends[1]) return '';
  return `${ends[0] || '?'} → ${ends[1] || '?'}`;
}

// Device ids a bus is soft-patched out to (the refs of its out_endpoints). Those hops are owned by
// the Soft patch tab, so the chain editor locks them and the flow shows them as outputs of the bus.
export function busSoftPatchDeviceIds(bus) {
  const ids = new Set();
  // The console summary exposes out_endpoints at the top level; the graph node keeps them in
  // attributes. Accept both so the helper works whichever object the caller has.
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  for (const ep of endpoints) {
    for (const ref of ep.refs || []) {
      if (ref.device_id != null) ids.add(String(ref.device_id));
    }
  }
  return ids;
}

// The signal-flow tree of a bus. The bus is always the source; nothing "feeds into" it. Everything
// else is an output: soft-patched outputs (out_endpoints) hang straight off the bus in parallel, and
// any device the user added further down the chain comes last, following the output it branches from.
// A console root hop (the list's mixer, dropped in the editor too) is removed — console and bus are
// one strip. Manual hops stored at position 0 are NOT a feed: they sort after the soft-patch outputs.
export function busFlowTree(bus, steps, devices, edges, isMixer = () => false) {
  const hasRootHop = edges.some((e) => e.attributes?.chain === bus.id && e.attributes?.first_point);
  const rootDevice = hasRootHop && steps.length
    ? devices.find((d) => d.id === steps[0].device_id)
    : null;
  const softIds = busSoftPatchDeviceIds(bus);
  // Drop a console root only when it is NOT itself the soft-patch output. When a bus is patched to
  // the console's own sockets (e.g. Out 2 -> GLD-80 ports 3-4), the backend stores just that one
  // mixer root point and it is the output — dropping it would hide the patch from the flow.
  const dropRoot = !!(rootDevice && isMixer(rootDevice) && !softIds.has(String(rootDevice.id)));

  const base = (dropRoot ? steps.slice(1) : steps).map((s) => ({ ...s }));
  if (dropRoot) {
    for (const s of base) {
      s.parent_index = s.parent_index == null || s.parent_index === 0 ? null : s.parent_index - 1;
    }
  }
  // Partition into soft-patch outputs and manual steps. Soft outputs are parallel children of the
  // bus (parent null). Manual steps come last: one patched forward from an output follows that output,
  // and a manual hop stored at position 0 (which soft-patch outputs hang off in the stored chain) is
  // chained after the last output rather than shown as a feed into the bus.
  // A device the bus leaves by is ONE box, however many endpoints (or stored hops) use it: AR2412
  // with Out 9-10 and Out 11-12 is one AR2412, not two. The other hops on that device are folded
  // into the first, and a manual step patched from one of them follows the merged box.
  const firstOn = new Map();
  const soft = [];
  for (const s of base.filter((x) => softIds.has(String(x.device_id)))) {
    const key = String(s.device_id);
    if (firstOn.has(key)) continue;
    firstOn.set(key, s);
    soft.push(s);
  }
  const mergedInto = new Map(
    base.filter((s) => softIds.has(String(s.device_id))).map((s) => [s, firstOn.get(String(s.device_id))]),
  );
  const manual = base.filter((s) => !softIds.has(String(s.device_id)));
  const ordered = [...soft, ...manual];
  const newIndex = new Map(ordered.map((s, i) => [s, i]));
  for (const [s, into] of mergedInto) newIndex.set(s, newIndex.get(into));
  const softIndices = soft.map((s) => newIndex.get(s));
  const lastSoftIndex = softIndices.length ? softIndices[softIndices.length - 1] : null;
  // Manual hops with no explicit "Från steg" follow the soft outputs one-to-one: the first follows
  // the first output, the second the second, and so on. Using the single lastSoftIndex for all of
  // them stacked every device onto the last output (e.g. two speakers both under "Out 2"). When
  // there are more hops than outputs, the extras repeat from the first output.
  let autoParent = 0;
  for (const s of ordered) {
    if (softIds.has(String(s.device_id))) {
      s.parent_index = null;
      // The sockets the bus leaves by are this box's outputs ("Out 9–10, Out 11–12"), printed on
      // the box. The link from the bus to it is the console's own transport (a dSnake, Dante), not
      // a cable, so it carries no label or connector, the same as a channel's soft patch.
      s.out_label = busDeviceOutLabel(bus, s.device_id) || '';
      s.patch_label = '';
      s.connector = '';
      s.transport = true;
      continue;
    }
    const oldParent = s.parent_index == null ? null : base[s.parent_index];
    // the hop it really hangs off names the out socket of the cable, even after that hop was
    // merged into one box with the device's other outputs
    if (oldParent?.out_port) {
      s.from_label = stepPortLabel(
        devices.find((d) => d.id === oldParent.device_id),
        oldParent.out_port,
        sideSocket(bus, oldParent, s.bus_connector),
      );
    }
    if (oldParent && newIndex.has(oldParent)) {
      s.parent_index = newIndex.get(oldParent);
    } else if (softIndices.length) {
      s.parent_index = softIndices[autoParent % softIndices.length];
      autoParent += 1;
    } else {
      s.parent_index = lastSoftIndex; // null when the bus has no soft outputs
    }
  }
  const tree = flowTree(bus.name, ordered, devices, { separateRoots: true });
  // Make the source node read "Bus" rather than the generic "Source".
  if (tree.length && tree[0].kind === 'source') tree[0].kind = 'bus';
  return tree;
}

// A readable label for the sockets a bus is soft-patched out to, e.g. "Out 3–4 / Out 2 (L)". Used on
// the locked hop in the chain editor, where the stored point itself has no patch_label.
export function busPatchLabel(bus) {
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const labels = endpoints.map((e) => {
    const run = socketRunText((e.refs || []).map((r) => r.socket));
    const side = e.side ? ` (${String(e.side).toUpperCase()})` : '';
    return run ? `Out ${run}${side}` : '';
  }).filter(Boolean);
  return [...new Set(labels)].join(' · ');
}

// The output socket a step's cable really leaves a stereo / LCR hop by. A soft-patched hop stores
// only its endpoint's first socket (the L of "Out 9-10"), and the step it feeds says which part of
// the bus it takes (`bus_connector` L / C / R). R of the 9-10 pair is Out 10, not Out 9. Without a
// side, or off an endpoint, the hop's own socket.
function sideSocket(bus, hop, side) {
  const own = Number(hop?.out_socket) || 1;
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const endpoint = endpoints.find((e) =>
    (e.refs || []).some(
      (r) => String(r.device_id) === String(hop?.device_id) && r.port_id === hop?.out_port && Number(r.socket) === own,
    ),
  );
  const refs = endpoint?.refs || [];
  const at = side ? (SIDES[refs.length] || []).indexOf(String(side).toUpperCase()) : -1;
  return at >= 0 && refs[at] ? Number(refs[at].socket) : own;
}

// The sockets a bus leaves one device by, each endpoint's run once: "Out 9–10, Out 11–12" or
// "Out 2 (L)". Empty when no endpoint uses the device.
export function busDeviceOutLabel(bus, deviceId) {
  const endpoints = bus?.out_endpoints || bus?.attributes?.out_endpoints || [];
  const labels = endpoints
    .map((e) => {
      const here = (e.refs || []).filter((r) => String(r.device_id) === String(deviceId));
      const run = socketRunText(here.map((r) => r.socket));
      const side = e.side ? ` (${String(e.side).toUpperCase()})` : '';
      return run ? `Out ${run}${side}` : '';
    })
    .filter(Boolean);
  return [...new Set(labels)].join(', ');
}

// Steps for a bus's Edit-patch dialog. Soft-patched output hops (out_endpoints) are flagged
// `softPatched` for a badge, but are ordinary editable steps (issue #263: their Out socket is the
// bus endpoint, editable here or in the Soft patch tab; the server keeps both in step). Other hops
// (a manual device such as a speaker further down the chain, or a manual hop stored at position 0)
// are listed as they are. Only a console root hop — the list's mixer feeding the bus, which is not itself a
// soft-patch output — is hidden, because the bus is the source. Steps keep their position and
// parent_index untouched: cleaned() saves every step back, so reindexing here would rewire the bus.
export function busChainEditorSteps(bus, steps, edges, devices = [], isMixer = () => false) {
  const hasRootHop = edges.some((e) => e.attributes?.chain === bus.id && e.attributes?.first_point);
  const softIds = busSoftPatchDeviceIds(bus);
  const rootDevice = hasRootHop && steps.length
    ? devices.find((d) => d.id === steps[0].device_id)
    : null;
  const claimed = new Set();
  return steps.map((s, i) => {
    // Only hide a console/mixer root hop (console and bus are one strip). A manual hop at position 0
    // (e.g. a speaker) is a real chain step and stays visible.
    const isConsoleRoot = !!(rootDevice && i === 0 && isMixer(rootDevice) && !softIds.has(String(s.device_id)));
    // A soft-patched hop's sockets live in out_endpoints, not in the stored point's patch_label. Give
    // the locked row a readable "Out 3–4" label so the editor shows which ports the bus leaves from.
    const patchLabel = softIds.has(String(s.device_id)) && !s.patch_label
      ? busPatchLabel(bus) || s.patch_label
      : s.patch_label;
    // A soft-patched step stands for one bus endpoint and shows it whole: its first socket and
    // width (`out_span`, 2 for a stereo pair, 3 for LCR, 1 for one side). The editor picks the pair
    // as one choice, and `endpoint_id` makes the save move the soft patch with it (server:
    // `patching.move_endpoints_to_hops`). A hop with no socket stored (saved before #263, or added
    // by the user on that device) takes the first endpoint on its device that no other step has.
    const endpoint = softIds.has(String(s.device_id)) ? endpointForStep(bus, s, claimed) : null;
    if (endpoint) claimed.add(endpoint);
    const first = endpoint?.refs?.[0];
    return {
      ...s,
      ...(first ? { out_port: first.port_id, out_socket: Number(first.socket) || 1 } : {}),
      ...(endpoint
        ? {
            endpoint_id: endpoint.id || null,
            out_span: endpoint.side ? 1 : (endpoint.refs || []).length || 1,
            // the endpoint's own sockets, so the editor can show "L 9, R 10" and pick one side
            endpoint_sockets: (endpoint.refs || []).map((r) => Number(r.socket) || 1),
          }
        : {}),
      patch_label: patchLabel,
      hidden: isConsoleRoot,
      softPatched: softIds.has(String(s.device_id)),
    };
  });
}

// The endpoint a soft-patched bus step stands for: the one holding the step's out socket (any of
// its sockets, so a hop on the R of a pair still finds the pair), else the first endpoint on the
// step's device that no earlier step took (`claimed`).
function endpointForStep(bus, step, claimed) {
  const endpoints = (bus?.out_endpoints || bus?.attributes?.out_endpoints || []).filter((e) =>
    (e.refs || []).some((r) => String(r.device_id) === String(step.device_id) && r.port_id),
  );
  const holding = step.out_port
    ? endpoints.find((e) =>
        (e.refs || []).some((r) => r.port_id === step.out_port && Number(r.socket) === Number(step.out_socket || 1)),
      )
    : null;
  return holding || endpoints.find((e) => !claimed.has(e)) || null;
}

export const powerInletLabel = (inlet) =>
  POWER_INLETS.find((i) => i.value === (inlet || 'iec_c13'))?.label || inlet;

// The lead a device needs to reach a node outlet: a detachable inlet (IEC C13 unless stated) needs
// a cable to the outlet's connector, a fixed Schuko cable only fits a Schuko outlet. Same wording as
// the power sheet (api/app/domains/reports/power_context.py).
export function cableFor(inlet, outletLabel) {
  const kind = inlet || 'iec_c13';
  if (kind === 'none') return '';
  if (kind === 'iec_c13') return `IEC C13 → ${outletLabel}`;
  if (kind === 'attached_schuko') return /schuko/i.test(outletLabel) || !outletLabel ? 'Fixed cable (Schuko)' : `Fixed Schuko → ${outletLabel}`;
  return `${powerInletLabel(kind)} → ${outletLabel}`;
}

// Output (bus) modes and the channels a bus has: a connection on the bus is for one of them
// (OutputPatchPoint.bus_connector). A mono bus has none. Names can also be typed in.
export const OUTPUT_MODES = [
  { value: 'mono', channels: [] },
  { value: 'stereo', channels: ['L', 'R'] },
  { value: 'stereo_sub', channels: ['L', 'R', 'Sub'] },
  { value: 'lcr', channels: ['L', 'C', 'R'] },
  { value: 'lcr_sub', channels: ['L', 'C', 'R', 'Sub'] },
  { value: '5.1', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs'] },
  { value: '7.1', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs', 'Lb', 'Rb'] },
  { value: '7.1.2', channels: ['L', 'R', 'C', 'LFE', 'Ls', 'Rs', 'Lb', 'Rb', 'Ltf', 'Rtf'] },
];
export const busChannelsFor = (mode) => OUTPUT_MODES.find((m) => m.value === mode)?.channels || [];

// The device type to give gear imported from a Stockwire product, from its category path.
// A stagebox / snake / multicore / IO / splitter product becomes digital_stagebox or
// analog_stagebox (digital when the category or name also names a digital transport:
// dante/dsnake/avb/madi). Classifying stageboxes correctly is what lets the soft-patch
// input-domain filter (backend console_input_devices) recognise imported stageboxes
// instead of letting them fall through to 'other' and be silently excluded.
export function deviceTypeFromCategory(category, name = '') {
  const c = String(category || '').toLowerCase();
  // Both the category and the product name are considered: a "Cameras" row named "PTZ" is a PTZ
  // camera, and an "I/O" row named "IO rack" is a stagebox. The name also carries the digital
  // transport hint (dante/dsnake/avb/madi) that promotes a stagebox to digital.
  const hay = `${c} ${String(name || '').toLowerCase()}`;
  if (/ptz/.test(hay)) return 'ptz_camera';
  if (/camera/.test(hay)) return 'camera';
  if (/projector/.test(hay)) return 'projector';
  if (/screen|display|monitor|led wall/.test(hay)) return 'screen';
  if (/switcher|vision mixer/.test(hay)) return 'switcher';
  if (/mixer|console/.test(hay)) return 'mixer';
  if (/stage\s?box|snake|multicore|splitter|\b(?:i\/o|io)\b/.test(hay)) {
    return /digital|dante|dsnake|d-snake|avb|madi/.test(hay)
      ? 'digital_stagebox'
      : 'analog_stagebox';
  }
  return 'other';
}

// The output patch points a speaker can be fed from: each point of each output's chain, labelled
// "output - label or connector - device" and valued with the legacy point id the element links to.
export function outputPointOptions(devices, edges) {
  const names = new Map(devices.map((d) => [d.id, d.name]));
  const options = [];
  for (const out of devices.filter((d) => d.kind === 'output')) {
    for (const edge of edges) {
      const attrs = edge.attributes || {};
      if (attrs.chain !== out.id) continue;
      const point = attrs.first_point || attrs;
      if (!point.point_id) continue;
      const device = names.get(attrs.first_point ? edge.src_device_id : edge.dst_device_id);
      const bits = [out.name, point.patch_label || point.connector, device].filter(Boolean);
      options.push({ value: point.point_id, label: bits.join(' · ') });
    }
  }
  return options;
}
