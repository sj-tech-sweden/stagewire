import { test, expect } from '@playwright/test';
import { apiErrorText } from '../../src/utils/errors';
import { GEAR_ELEMENTS, isSpeakerType } from '../../src/utils/plotObjects';
import {
  convertedElementPlacement,
  isSidewaysTurn,
  uprightTurn,
  catalogQuery,
  deviceFromProduct,
  boxFor,
  modeAttributes,
  modesForType,
  dmxTree,
  universeSource,
  universesOf,
  fixturesOf,
  isFixtureNode,
  deviceCreateBody,
  chainDeviceOptions,
  findDeviceByName,
  guessChainDevice,
  isNewDeviceValue,
  newChainDeviceBody,
  newDeviceName,
  newDeviceValue,
  deviceForm,
  devicePatch,
  portGroups,
  portsFromGroups,
  chainForm,
  busFlowTree,
  busChainEditorSteps,
  busPatchLabel,
  stereoPairPlan,
  mixerSpecsOf,
  portUsage,
  chainDevices,
  isOrphanedBySource,
  physicalHintKey,
  mixerSlotsToAdd,
  stereoView,
  chainSteps,
  videoChainForm,
  videoChainNames,
  videoRowsOf,
  stockwireAssetOf,
  addConnector,
  outputPointOptions,
  cableFor,
  powerInletLabel,
  flowTree,
  connectorGroupsFromProduct,
  fillFormFromSpecs,
  dsnakeLinkGroup,
  DSNAKE_KINDS,
  isDsnakeGroup,
  deviceTypeFromDeviceClass,
  dsnakeDefaultName,
  foldDsnakeLinks,
  expandGroups,
  CONNECTOR_PRESETS,
  CONNECTOR_CHOICES,
  connectorLabel,
  powerTreeRows,
  outputsLabel,
  loadStatusColor,
  channelFlowsForDevice,
  channelFlowTree,
  longFeeds,
  cordFor,
  POWER_INLETS,
  channelsOf,
  nextChannelNumber,
  centerOf,
  devicesShownAsElements,
  deviceHintsFor,
  plotDevicesFor,
  cableAnchorsFor,
  linkedDeviceIdOf,
  drawnIdOf,
  domainForCategory,
  deviceTypeFromCategory,
  isVirtual,
  linkRoleFor,
  dropPosition,
  suggestPorts,
  edgeRows,
  needsBookingRequest,
  phaseStatus,
  visibleOnLayers,
  duplicateDevicePayload,
} from '../../src/utils/workspace';

test('categories map to a domain and unknown ones stay "other"', () => {
  expect(domainForCategory('Microphones')).toBe('audio');
  expect(domainForCategory('Moving lights')).toBe('lighting');
  expect(domainForCategory('Video > Cameras')).toBe('video');
  expect(domainForCategory('Power distro')).toBe('power');
  expect(domainForCategory('Cases')).toBe('other');
  expect(domainForCategory(null)).toBe('other');
  // Subwoofers/loudspeakers are audio gear, not "other" (Stockwire category wording varies)
  expect(domainForCategory('Subwoofers')).toBe('audio');
  expect(domainForCategory('Loudspeakers')).toBe('audio');
  expect(domainForCategory('Högtalare')).toBe('audio');
});

test('stageboxes classify digital vs analog from category and name, non-stagebox categories stay other', () => {
  // A stagebox / snake / multicore / splitter / IO product becomes a stagebox; digital transports
  // (dante/dsnake/avb/madi) make it a digital_stagebox. This is what lets the backend soft-patch
  // input-domain filter recognise imported stageboxes instead of dropping them to 'other'.
  expect(deviceTypeFromCategory('Stageboxes', 'AR2412')).toBe('analog_stagebox');
  expect(deviceTypeFromCategory('Digital Stagebox', 'dLive DM48')).toBe('digital_stagebox');
  expect(deviceTypeFromCategory('Stagebox', 'Dante stagebox')).toBe('digital_stagebox');
  expect(deviceTypeFromCategory('Snake', 'dsnake AR2412')).toBe('digital_stagebox');
  expect(deviceTypeFromCategory('Multicore', 'analog multicore')).toBe('analog_stagebox');
  expect(deviceTypeFromCategory('Splitter', 'active split')).toBe('analog_stagebox');
  expect(deviceTypeFromCategory('I/O', 'IO rack')).toBe('analog_stagebox');
  // non-stagebox audio gear is not a stagebox
  expect(deviceTypeFromCategory('Microphones', 'SM58')).toBe('other');
  expect(deviceTypeFromCategory('Mixer', 'GLD-80')).toBe('mixer');
  expect(deviceTypeFromCategory('Cameras', 'PTZ')).toBe('ptz_camera');
  expect(deviceTypeFromCategory(null)).toBe('other');
});

test('a catalog product becomes a device bound to its Stockwire product', () => {
  const device = deviceFromProduct(
    { id: 42, name: 'SM58', category: 'Microphones', power_consumption_watts: '0', weight_kg: '0.3', booked: false },
    { parentId: 'case-1' },
  );
  expect(device).toMatchObject({
    domain: 'audio',
    name: 'SM58',
    stockwire_product_id: '42',
    stockwire_booked: false,
    case_parent_id: 'case-1',
    attributes: { weight_kg: 0.3 },
  });
  expect(needsBookingRequest(device)).toBe(true);
  expect(needsBookingRequest({ ...device, stockwire_booked: true })).toBe(false);
  expect(needsBookingRequest({ ...device, stockwire_booked: null })).toBe(false);
});

test('edge rows resolve device names and survive a missing device', () => {
  const rows = edgeRows(
    [{
      id: 'e',
      signal: 'audio',
      src_device_id: 'a',
      src_port: 'out',
      dst_device_id: 'x',
      dst_port: 'in',
      channels: 1,
      revision: 2,
      attributes: { patch_label: 'Stage left', connector: 'XLR3' },
    }],
    [{ id: 'a', name: 'Mic' }],
  );
  expect(rows[0]).toMatchObject({
    from: 'Mic',
    to: '?',
    revision: 2,
    patchLabel: 'Stage left',
    connector: 'XLR3',
  });
});

test('layer toggles hide a domain but never hide uncategorised devices', () => {
  const layers = { audio: false, lighting: true };
  expect(visibleOnLayers({ domain: 'audio' }, layers)).toBe(false);
  expect(visibleOnLayers({ domain: 'lighting' }, layers)).toBe(true);
  expect(visibleOnLayers({ domain: 'power' }, layers)).toBe(true);
  expect(visibleOnLayers({ domain: 'other' }, layers)).toBe(true);
});

test('phase load levels flag warn above 80% and over above the limit', () => {
  const status = phaseStatus({ L1: 3000, L2: 4000, L3: 100, imbalance_pct: 40 }, 3680);
  expect(status.L1.level).toBe('warn');
  expect(status.L2.level).toBe('over');
  expect(status.L3.level).toBe('ok');
  expect(status.imbalanceLevel).toBe('warn');
});

test('catalog query repeats multi-value facets the way FastAPI expects', () => {
  const qs = catalogQuery({ q: 'sm', categories: ['A', 'B'], manufacturers: ['Shure'], jobId: '7' }).toString();
  expect(qs).toContain('category=A&category=B');
  expect(qs).toContain('manufacturer=Shure');
  expect(qs).toContain('job_id=7');
  expect(qs).not.toContain('[]');
});

test('port suggestion needs an output, an input, the same signal and mating connectors', () => {
  const mic = { domain: 'audio', ports: [{ id: 'out', direction: 'out', signal: 'audio', connector: 'XLR3' }] };
  const box = {
    domain: 'audio',
    ports: [
      { id: 'dmx-in', direction: 'in', signal: 'dmx', connector: 'xlr5' },
      { id: 'in-xlr3', direction: 'in', signal: 'audio', connector: 'xlr3' },
    ],
  };
  expect(suggestPorts(mic, box)).toEqual({ srcPort: 'out', dstPort: 'in-xlr3', signal: 'audio' });
  expect(suggestPorts(box, mic)).toBeNull();
  expect(suggestPorts({ domain: 'audio', ports: [] }, box)).toBeNull();
  const video = { domain: 'video', ports: [{ id: 'in', direction: 'in', signal: 'video', connector: 'sdi' }] };
  expect(suggestPorts(mic, video)).toBeNull();
});

test('drop positions snap to the grid and never go negative', () => {
  const rect = { left: 100, top: 50 };
  expect(dropPosition(260, 130, rect, 0.8)).toEqual({ x: 200, y: 100 });
  expect(dropPosition(90, 40, rect, 0.8)).toEqual({ x: 0, y: 0 });
});

test('phase status uses the limit reported by the API', () => {
  const status = phaseStatus({ L1: 6000, L2: 0, L3: 0, imbalance_pct: 0, limit_w: 7360 });
  expect(status.L1.level).toBe('warn');
  expect(phaseStatus({ L1: 6000, L2: 0, L3: 0 }).L1.level).toBe('over');
});

test('channel, output, list and video chain nodes are virtual, gear is not', () => {
  for (const kind of ['channel', 'output', 'channel_list', 'video_input', 'video_destination']) {
    expect(isVirtual({ kind })).toBe(true);
  }
  for (const kind of ['mixer', 'analog_stagebox', 'fixture', 'case', '']) {
    expect(isVirtual({ kind })).toBe(false);
  }
});

test('plot elements are drawn at their real size and rotate about their top-left corner', () => {
  const element = {
    kind: 'plot_element',
    canvas_x_cm: 100,
    canvas_y_cm: 50,
    canvas_rotation: 90,
    attributes: { width_cm: 200, depth_cm: 100 },
  };
  expect(boxFor(element, 0.5)).toEqual({ w: 100, h: 50 });
  // gear is 60 x 30 cm unless sized (or unless it matches an "Add gear" preset, which has its own
  // default: a mixer is 90 x 45), never smaller than a tappable minimum, and scales as a whole
  expect(boxFor({ kind: 'other' }, 1)).toEqual({ w: 60, h: 30 });
  expect(boxFor({ kind: 'mixer' }, 1)).toEqual({ w: 90, h: 45 });
  expect(boxFor({ kind: 'other' }, 0.1)).toEqual({ w: 28, h: 16 });
  expect(boxFor({ kind: 'mixer', attributes: { width_cm: 100, depth_cm: 40 } }, 1, 0.5)).toEqual({ w: 50, h: 20 });
  const [x, y] = centerOf(element, 1);
  expect(Math.round(x)).toBe(50);
  expect(Math.round(y)).toBe(150);
});

test('a device with a plot element is hidden from the canvas, other links are not', () => {
  const shown = devicesShownAsElements([
    { signal: 'link', dst_device_id: 'stagebox', attributes: { role: 'device' } },
    { signal: 'link', dst_device_id: 'channel', attributes: { role: 'channel' } },
    { signal: 'audio', dst_device_id: 'desk', attributes: {} },
  ]);
  expect([...shown]).toEqual(['stagebox']);
});

// The editor and the crew map draw the same nodes from the same helpers (issue #262: the crew map
// dropped every plot element and drew element-linked devices as bare boxes).
test('the plot draws placed elements and gear, but not virtual nodes or devices shown as elements', () => {
  const devices = [
    { id: 'bench', kind: 'plot_element', canvas_x_cm: -200, canvas_y_cm: 900, attributes: { preset_id: 'generic_item' } },
    { id: 'el-dxr', kind: 'plot_element', canvas_x_cm: 50, canvas_y_cm: 60, attributes: {} },
    { id: 'dxr', kind: 'speaker', name: 'DXR10', canvas_x_cm: 400, canvas_y_cm: 400 },
    { id: 'desk', kind: 'mixer', name: 'GLD-80', canvas_x_cm: 1200, canvas_y_cm: 1500 },
    { id: 'loose', kind: 'mic', canvas_x_cm: null, canvas_y_cm: null },
    { id: 'ch1', kind: 'channel', canvas_x_cm: 0, canvas_y_cm: 0 },
  ];
  const edges = [
    { signal: 'link', src_device_id: 'el-dxr', dst_device_id: 'dxr', attributes: { role: 'device' } },
    { signal: 'audio', src_device_id: 'dxr', dst_device_id: 'desk', attributes: {} },
  ];
  expect(plotDevicesFor(devices, edges).map((d) => d.id)).toEqual(['bench', 'el-dxr', 'desk']);
  expect(deviceHintsFor(devices, edges)).toEqual({ 'el-dxr': 'speaker DXR10' });
  // the cable to the DXR ends at its element, under the device's id
  expect(cableAnchorsFor(devices, edges)).toEqual([{ ...devices[1], id: 'dxr' }]);
  expect(linkedDeviceIdOf('el-dxr', edges)).toBe('dxr');
  expect(linkedDeviceIdOf('bench', edges)).toBeNull();
  // the crew map highlights the element a selected device is drawn through, else the device itself
  expect(drawnIdOf('dxr', edges)).toBe('el-dxr');
  expect(drawnIdOf('desk', edges)).toBe('desk');
  expect(drawnIdOf(null, edges)).toBeNull();
});

test('a plot element links to a channel, video input, power node or device by what it is dropped on', () => {
  expect(linkRoleFor({ kind: 'channel' })).toBe('channel');
  expect(linkRoleFor({ kind: 'video_input' })).toBe('video_input');
  expect(linkRoleFor({ kind: 'distro', domain: 'power' })).toBe('power_node');
  expect(linkRoleFor({ kind: 'mixer', domain: 'audio' })).toBe('device');
});

const names = [
  { id: 'box', name: 'Stagebox', kind: 'analog_stagebox' },
  { id: 'desk', name: 'Desk', kind: 'mixer' },
  { id: 'amp', name: 'Amp', kind: 'amp' },
];

test('a channel chain reads in order and rebuilds into the dialog form', () => {
  const channel = { id: 'ch', name: 'Vox', kind: 'channel' };
  const edges = [
    { src_device_id: 'box', dst_device_id: 'desk', signal: 'audio', attributes: { chain: 'ch', position: 0, connector: 'XLR', patch_label: 'In 3' } },
    { src_device_id: 'desk', dst_device_id: 'ch', signal: 'audio', attributes: { chain: 'ch', position: 1, connector: 'Dante' } },
    { src_device_id: 'x', dst_device_id: 'amp', attributes: { chain: 'other', position: 0 } },
  ];
  expect(chainSteps(channel, edges, names)).toEqual(['Stagebox', 'Desk']);
  const form = chainForm(channel, edges, names);
  expect(form).toEqual([
    { device_id: 'box', connector: 'XLR', patch_label: 'In 3', in_port: '', out_port: '', notes: '', parent_index: null },
    { device_id: 'desk', connector: 'Dante', patch_label: '', in_port: '', out_port: '', notes: '', parent_index: null },
  ]);
  const mic = { id: 'mic', name: 'Mic' };
  const flow = channelFlowTree(
    channel,
    [{ src_device_id: 'mic', dst_device_id: 'box', signal: 'audio' }, ...edges],
    [...names, channel, mic],
    'Vox',
    form,
  )[0];
  expect([
    flow.label,
    flow.children[0].label,
    flow.children[0].children[0].label,
    flow.children[0].children[0].children[0].label,
  ])
    .toEqual(['Mic', 'Stagebox', 'Desk', 'Vox']);
  expect(flow.children[0].children[0].children[0].kind).toBe('channel');

  const legacyFlow = channelFlowTree(
    channel,
    [
      { src_device_id: 'ch', dst_device_id: 'desk', attributes: { chain: 'ch', position: 1 } },
      { src_device_id: 'ch', dst_device_id: 'box', attributes: { chain: 'ch', position: 0 } },
    ],
    [...names, channel],
    'Vox',
    form,
  )[0];
  expect([legacyFlow.label, legacyFlow.children[0].label, legacyFlow.children[0].children[0].label])
    .toEqual(['Stagebox', 'Desk', 'Vox']);
});

test('a Stockwire asset summary keeps the scanned code separate from its canonical id', () => {
  expect(
    stockwireAssetOf({
      stockwire_device_id: '42',
      attributes: {
        stockwire_asset_code: 'TAG-42',
        stockwire_asset_tag: 'TAG-42',
        stockwire_asset_serial: 'SN-42',
        stockwire_asset_barcode: 'BAR-42',
        stockwire_asset_qr_code: 'QR-42',
        stockwire_asset_rfid: 'RFID-42',
      },
    }),
  ).toEqual({
    isBound: true,
    canonicalId: '42',
    code: 'TAG-42',
    tag: 'TAG-42',
    serial: 'SN-42',
    barcode: 'BAR-42',
    qrCode: 'QR-42',
    rfid: 'RFID-42',
    description: null,
  });
  expect(stockwireAssetOf({ stockwire_device_id: 'legacy-asset-id' }).code).toBe(
    'legacy-asset-id',
  );
});

test('an output chain starts at the console and keeps its branches', () => {
  const edges = [
    {
      src_device_id: 'desk',
      dst_device_id: 'bus',
      attributes: { chain: 'bus', first_point: { position: 0, point_id: 'p0', connector: '' } },
    },
    { src_device_id: 'bus', dst_device_id: 'amp', attributes: { chain: 'bus', position: 1, point_id: 'p1' } },
    { src_device_id: 'bus', dst_device_id: 'box', attributes: { chain: 'bus', position: 2, point_id: 'p2', parent_id: 'p0' } },
  ];
  expect(chainSteps({ id: 'bus' }, edges, names)).toEqual(['Desk', 'Amp', 'Stagebox']);
  expect(chainForm({ id: 'bus' }, edges, names).map((s) => s.parent_index)).toEqual([null, null, 0]);
});

test('channels are listed by number and the next number follows the highest', () => {
  const devices = [
    { id: 'a', kind: 'channel', attributes: { list_id: 'L', channel_number: 10 } },
    { id: 'b', kind: 'channel', attributes: { list_id: 'L', channel_number: 2 } },
    { id: 'c', kind: 'channel', attributes: { list_id: 'other', channel_number: 99 } },
  ];
  const mine = channelsOf(devices, 'L');
  expect(mine.map((c) => c.id)).toEqual(['b', 'a']);
  expect(nextChannelNumber(mine)).toBe(11);
  expect(nextChannelNumber([])).toBe(1);
});

test('only ports with a connector or channel count are connector groups', () => {
  const ports = [
    { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 32 },
    { id: 'out-audio', direction: 'out', signal: 'audio' },
  ];
  // A group also carries the optional interface `name` and the port `signal` so the editor can
  // show/round-trip them; an unnamed, un-signalled XLR group has both null.
  expect(portGroups(ports)).toEqual([{ direction: 'in', connector: 'xlr3', count: 32, name: null, signal: null }]);
});

test('editing groups keeps generic ports and gives every port a unique id', () => {
  const existing = [{ id: 'out-audio', direction: 'out', signal: 'audio' }];
  const ports = portsFromGroups(
    [
      { direction: 'in', connector: 'XLR3', count: 16 },
      { direction: 'in', connector: 'XLR3', count: 8 },
      { direction: 'out', connector: '', count: 4 },
    ],
    existing,
    'analog_stagebox',
  );
  expect(ports.map((p) => p.id)).toEqual(['in-xlr3', 'in-xlr3-2', 'out-x', 'out-audio']);
  expect(ports[0]).toMatchObject({ connector: 'xlr3', channels: 16, signal: 'audio' });
  expect(portsFromGroups([{ direction: 'out', connector: 'SDI', count: 2 }], [], 'camera')[0].signal).toBe('video');
});

test('a device form round-trips into a patch that clears emptied fields and keeps other attributes', () => {
  const node = {
    name: 'Cam',
    kind: 'camera',
    notes: '',
    attributes: { weight_kg: 2, max_distance_m: 30, device_type: 'camera', custom: 'keep' },
    ports: [{ id: 'out-sdi', direction: 'out', connector: 'sdi', channels: 2 }],
  };
  const form = deviceForm(node);
  expect(form).toMatchObject({ device_type: 'camera', weight_kg: 2, max_distance_m: 30 });
  form.max_distance_m = '';
  form.focal_min_mm = '4.3';
  const patch = devicePatch(node, form);
  expect(patch.attributes).toMatchObject({ weight_kg: 2, max_distance_m: null, focal_min_mm: 4.3 });
  expect(patch.attributes).not.toHaveProperty('custom');
  expect(patch.ports).toHaveLength(1);
  const body = deviceCreateBody({ ...form, power_w: 120, ports: [{ direction: 'out', connector: 'SDI', count: 2 }] });
  expect(body).toMatchObject({ name: 'Cam', device_type: 'camera', power_watts: 120, focal_min_mm: '4.3' });
  expect(body).not.toHaveProperty('max_distance_m');
});

test('fixtures are found by their DMX patch and listed by universe then address', () => {
  const devices = [
    { id: 'a', name: 'B', kind: 'fixture', attributes: { universe: 2, dmx_address: 1 } },
    { id: 'b', name: 'A', kind: 'other', attributes: { universe: 1, dmx_address: 30 } },
    { id: 'c', name: 'C', kind: 'fixture', attributes: { universe: 1, dmx_address: 1 } },
    { id: 'd', name: 'Desk', kind: 'mixer', attributes: {} },
    { id: 'e', name: 'Spot', kind: 'plot_element', attributes: { universe: 1 } },
  ];
  expect(isFixtureNode(devices[3])).toBe(false);
  expect(fixturesOf(devices).map((d) => d.id)).toEqual(['c', 'b', 'a']);
});

test('a universe chain skips its source edge, finds its source device and keeps parents', () => {
  const uni = { id: 'u1', kind: 'dmx_universe', name: 'U1', position: 1 };
  const edges = [
    { src_device_id: 'desk', dst_device_id: 'u1', attributes: { chain: 'u1' } },
    { src_device_id: 'u1', dst_device_id: 'box', attributes: { chain: 'u1', position: 0, step_id: 's0', connector: 'XLR5', in_port: 'In' } },
    { src_device_id: 'box', dst_device_id: 'amp', attributes: { chain: 'u1', position: 1, step_id: 's1', parent_id: 's0' } },
  ];
  expect(universeSource(uni, edges)).toBe('desk');
  expect(chainSteps(uni, edges, names)).toEqual(['Stagebox', 'Amp']);
  const form = chainForm(uni, edges, names);
  expect(form.map((s) => s.parent_index)).toEqual([null, 0]);
  expect(form[0]).toMatchObject({ connector: 'XLR5', in_port: 'In' });
  expect(universesOf([{ id: 'x', kind: 'fixture', position: 0 }, uni, { id: 'u0', kind: 'dmx_universe', position: 0 }]).map((d) => d.id)).toEqual(['u0', 'u1']);
});

test('universe nodes are virtual: never drawn on the canvas or listed as gear', () => {
  expect(isVirtual({ kind: 'dmx_universe' })).toBe(true);
});

test('the DMX flow tree nests steps under their parents and tells fixtures from devices', () => {
  const uni = { id: 'u1' };
  const devices = [
    { id: 'a', name: 'Wash A', kind: 'fixture', attributes: { universe: 1 } },
    { id: 'b', name: 'Wash B', kind: 'fixture', attributes: { universe: 1 } },
    { id: 's', name: 'Splitter', kind: 'other', attributes: {} },
  ];
  const edges = [
    { src_device_id: 'u1', dst_device_id: 'a', attributes: { chain: 'u1', step_id: 's0', position: 0, connector: 'XLR5' } },
    { src_device_id: 'a', dst_device_id: 'b', attributes: { chain: 'u1', step_id: 's1', position: 1, parent_id: 's0' } },
    { src_device_id: 'u1', dst_device_id: 's', attributes: { chain: 'u1', step_id: 's2', position: 2 } },
    { src_device_id: 'desk', dst_device_id: 'u1', attributes: { chain: 'u1' } },
  ];
  const tree = dmxTree(uni, edges, devices);
  expect(tree.map((n) => [n.label, n.kind])).toEqual([['Wash A', 'fixture'], ['Splitter', 'device']]);
  expect(tree[0].children.map((n) => n.label)).toEqual(['Wash B']);
  expect(tree[0].connector).toBe('XLR5');
});

test('library modes are found by type name and bring their footprint', () => {
  const types = [
    { name: 'LED wash', modes: [{ name: '16ch', footprint: 16, position: 1 }, { name: '8ch', footprint: 8, position: 0 }] },
    { name: 'Spot', modes: [] },
  ];
  expect(modesForType(types, ' led WASH ').map((m) => m.name)).toEqual(['8ch', '16ch']);
  expect(modesForType(types, 'Unknown')).toEqual([]);
  expect(modesForType(types, null)).toEqual([]);
  expect(modeAttributes(types[0].modes[0])).toEqual({ channel_mode: '16ch', footprint: 16 });
});

test('a legacy Stockwire asset ID attribute remains readable', () => {
  expect(
    stockwireAssetOf({
      attributes: {
        stockwire_asset_id: 'LEGACY-42',
        stockwire_asset_code: 'OLD-TAG',
      },
    }),
  ).toMatchObject({ isBound: true, canonicalId: null, code: 'OLD-TAG' });
});

test('only a universe skips the edge that feeds it: other chains keep every step', () => {
  const channel = { id: 'ch', kind: 'channel' };
  const edges = [{ src_device_id: 'x', dst_device_id: 'ch', attributes: { chain: 'ch', position: 0 } }];
  expect(chainForm(channel, edges, [{ id: 'ch', name: 'Ch' }, { id: 'x', name: 'X' }])).toHaveLength(1);
});

test('video rows are listed per list and in number order', () => {
  const devices = [
    { id: 'a', kind: 'video_input', position: 2, attributes: { list_id: 'L' } },
    { id: 'b', kind: 'video_input', position: 1, attributes: { list_id: 'L' } },
    { id: 'c', kind: 'video_input', position: 1, attributes: { list_id: 'M' } },
    { id: 'd', kind: 'video_destination', position: 1, attributes: { list_id: 'L' } },
  ];
  expect(videoRowsOf(devices, 'L', 'video_input').map((d) => d.id)).toEqual(['b', 'a']);
  expect(isVirtual({ kind: 'video_list' })).toBe(true);
});

test('a video chain is rebuilt from its edges and from the roots kept on the destination', () => {
  const gear = [
    { id: 'conv', name: 'Converter' },
    { id: 'sw', name: 'Switcher' },
    { id: 'screen', name: 'Screen' },
  ];
  const input = { id: 'cam' };
  const inputEdges = [
    { dst_device_id: 'sw', attributes: { chain: 'cam', point_id: 'p1', position: 1, input_port: 'In 1' } },
    { dst_device_id: 'conv', attributes: { chain: 'cam', point_id: 'p0', position: 0, connector: 'SDI' } },
  ];
  expect(videoChainNames(input, inputEdges, gear)).toEqual(['Converter', 'Switcher']);
  expect(videoChainForm(input, inputEdges, gear)[1].input_port).toBe('In 1');

  const output = { id: 'dest', attributes: { roots: [{ device_id: 'sw', point_id: 'r', position: 0 }] } };
  const outputEdges = [
    { dst_device_id: 'screen', attributes: { chain: 'dest', point_id: 'p1', position: 1, parent_id: 'r' } },
  ];
  expect(videoChainNames(output, outputEdges, gear)).toEqual(['Switcher', 'Screen']);
  expect(videoChainForm(output, outputEdges, gear).map((s) => s.parent_index)).toEqual([null, 0]);
});

test('the power tree is listed under its parents and orphans are still shown', () => {
  const nodes = [
    { id: 'b', parent_id: 'a' },
    { id: 'a', parent_id: null },
    { id: 'c', parent_id: 'b' },
    { id: 'x', parent_id: 'missing' },
  ];
  expect(powerTreeRows(nodes).map((n) => [n.id, n.depth])).toEqual([
    ['a', 0],
    ['b', 1],
    ['c', 2],
    ['x', 0],
  ]);
  expect(outputsLabel([{ connector: 'schuko', count: 4, phase: 'L1' }, { connector: 'cee16', count: 1 }])).toBe(
    '4× schuko L1, 1× cee16',
  );
  expect(loadStatusColor('over')).toBe('negative');
  expect(loadStatusColor('whatever')).toBe('grey');
  expect(isVirtual({ kind: 'rigging_point' })).toBe(true);
});

test('a connector preset adds a group, or raises the count of the same connector and direction', () => {
  const xlrIn = CONNECTOR_PRESETS.find((p) => p.label === 'XLR ×8 in')!;
  const once = addConnector([], xlrIn);
  expect(once).toEqual([{ direction: 'in', connector: 'xlr3', count: 8 }]);
  expect(addConnector(once, xlrIn)[0].count).toBe(16);
  const out = addConnector(once, { connector: 'xlr3', direction: 'out', count: 8 });
  expect(out).toHaveLength(2);
});

test('dSnake is a selectable digital connector, added through its own plain-language link kinds', () => {
  // dSnake must be pickable in the connector vocabulary, but it is no longer one of the generic
  // connector chips: the device editor has a dedicated dSnake section (see DSNAKE_KINDS) because a
  // bare "dSnake" row said nothing about what the link is for.
  expect(CONNECTOR_CHOICES.find((c) => c.value === 'dsnake')).toEqual({ value: 'dsnake', label: 'dSnake' });
  expect(connectorLabel('dsnake')).toBe('dSnake');
  expect(CONNECTOR_PRESETS.find((p) => p.connector === 'dsnake')).toBeUndefined();
  expect(DSNAKE_KINDS.map((k) => k.role)).toEqual(['uplink', 'downlink', 'monitor']);
  // a link is a two-way, unconfigured link (count null) carrying data, with its role and a name
  const link = dsnakeLinkGroup('uplink');
  expect(link).toMatchObject({ direction: 'both', connector: 'dsnake', count: null, signal: 'data', role: 'uplink', name: 'dSnake', count_in: null, count_out: null });
  expect(dsnakeLinkGroup('downlink').name).toBe('dSnake Expander');
  expect(isDsnakeGroup(link)).toBe(true);
  expect(isDsnakeGroup({ connector: 'xlr3' })).toBe(false);
  // as ports: an in and an out, both carrying the role and the name, and folded back into one group
  const ports = portsFromGroups([link], [], 'digital_stagebox');
  expect(ports.map((p) => [p.direction, p.connector, p.channels, p.role, p.label])).toEqual([
    ['in', 'dsnake', null, 'uplink', 'dSnake'],
    ['out', 'dsnake', null, 'uplink', 'dSnake'],
  ]);
  expect(portGroups(ports)).toEqual([
    { direction: 'both', connector: 'dsnake', count: null, name: 'dSnake', signal: 'data', role: 'uplink', count_in: null, count_out: null },
  ]);
  // AVB and MADI keep their bidirectional, unconfigured presets
  for (const conn of ['avb', 'madi']) {
    expect(CONNECTOR_PRESETS.find((p) => p.connector === conn)).toMatchObject({ direction: 'both', count: null });
  }
});

test('two dSnake links of different kinds are never folded into one group or merged', () => {
  const up = dsnakeLinkGroup('uplink');
  const exp = dsnakeLinkGroup('downlink');
  const ports = portsFromGroups([up, exp], [], 'digital_stagebox');
  expect(ports).toHaveLength(4);
  expect(new Set(ports.map((p) => p.id)).size).toBe(4);
  expect(portGroups(ports).map((g) => [g.name, g.role])).toEqual([
    ['dSnake', 'uplink'],
    ['dSnake Expander', 'downlink'],
  ]);
  // adding a role-carrying link through addConnector appends it instead of merging counts
  const added = addConnector([up], { connector: 'dsnake', direction: 'both', role: 'downlink', name: 'dSnake Expander' });
  expect(added).toHaveLength(2);
  expect(added[1]).toMatchObject({ role: 'downlink', name: 'dSnake Expander' });
});

test('a device from the catalog keeps its dSnake link roles and cable limit, and its device class sets the type', () => {
  const form = deviceForm(null);
  fillFormFromSpecs(
    form,
    { id: 5, name: 'AR2412' },
    {
      device_class: 'stagebox',
      connector_groups: [
        { connector: 'xlr3', direction: 'in', count: 24 },
        { connector: 'dsnake', direction: 'in', count: 24, signal: 'data', name: 'dSnake', role: 'uplink', max_cable_m: 100 },
        { connector: 'dsnake', direction: 'out', count: 12, signal: 'data', name: 'dSnake', role: 'uplink', max_cable_m: 100 },
      ],
    },
  );
  // the catalog's in and out groups arrive as ONE link, with its own input and output counts
  const links = form.ports.filter((g) => g.connector === 'dsnake');
  expect(links).toHaveLength(1);
  expect(links[0]).toMatchObject({ direction: 'both', role: 'uplink', max_cable_m: 100, name: 'dSnake', count_in: 24, count_out: 12 });
  expect(form.device_type).toBe('digital_stagebox');
  // the class beats a guess from the name
  expect(deviceTypeFromDeviceClass('mixer', [])).toBe('mixer');
  expect(deviceTypeFromDeviceClass('stagebox', [{ connector: 'xlr3' }])).toBe('analog_stagebox');
  expect(deviceTypeFromDeviceClass('stagebox', [{ connector: 'DANTE' }])).toBe('digital_stagebox');
  expect(deviceTypeFromDeviceClass('personal_monitor', [])).toBeNull();
  expect(deviceTypeFromDeviceClass(undefined, [])).toBeNull();
});

test('a bidirectional connector is two ports and shows as one group again', () => {
  const groups = [{ direction: 'both', connector: 'dante', count: 1 }];
  const ports = portsFromGroups(groups, [], 'mixer');
  expect(ports.map((p) => [p.direction, p.connector, p.channels])).toEqual([
    ['in', 'dante', 1],
    ['out', 'dante', 1],
  ]);
  expect(new Set(ports.map((p) => p.id)).size).toBe(2);
  // portGroups reports the (optional) name and the port signal alongside direction/connector/count.
  expect(portGroups(ports)).toEqual([{ direction: 'both', connector: 'dante', count: 1, name: null, signal: 'audio' }]);
  expect(expandGroups(groups).map((g) => g.direction)).toEqual(['in', 'out']);
  // different counts are two different groups, not a bidirectional one
  expect(
    portGroups([
      { id: 'a', direction: 'in', connector: 'xlr3', channels: 8 },
      { id: 'b', direction: 'out', connector: 'xlr3', channels: 4 },
    ]),
  ).toHaveLength(2);
});

test('extension cords are suggested for feeds longer than the threshold, rounded up to a stock length', () => {
  expect([1, 5, 5.1, 12, 60].map(cordFor)).toEqual([2, 5, 10, 15, 60]);
  const nodes = [
    { id: 'src', kind: 'source', parent_id: null, venue_outlet_id: 'o1', x_cm: null, y_cm: null },
    { id: 'near', kind: 'distro', parent_id: 'src', x_cm: 300, y_cm: 0 },
    { id: 'far', kind: 'distro', parent_id: 'src', x_cm: 1200, y_cm: 500 },
    { id: 'cord', kind: 'extension', parent_id: 'src', x_cm: 5000, y_cm: 0 },
    { id: 'behind', kind: 'breakout', parent_id: 'cord', x_cm: 9000, y_cm: 0 },
    { id: 'unplaced', kind: 'distro', parent_id: 'src' },
  ];
  const found = longFeeds(nodes, [{ id: 'o1', x_cm: 0, y_cm: 0 }], 5);
  expect(found.map((f) => [f.node.id, f.metres, f.length])).toEqual([['far', 13, 15]]);
  expect(longFeeds(nodes, [{ id: 'o1', x_cm: 0, y_cm: 0 }], 1).map((f) => f.node.id)).toEqual(['far', 'near']);
  expect(POWER_INLETS[0].value).toBe('iec_c13');
});

test('a Stockwire product brings its connector groups, power inlet and ports, in both spec forms', () => {
  const groups = connectorGroupsFromProduct({
    specs: {
      connectors: [
        'SDI',
        { connector: 'XLR3', direction: 'output', count: 8, signal: 'audio' },
        { type: 'dante' },
        { name: ' ' },
      ],
    },
  });
  expect(groups).toEqual([
    { direction: 'both', connector: 'sdi', count: 1, signal: null },
    { direction: 'out', connector: 'xlr3', count: 8, signal: 'audio' },
    { direction: 'both', connector: 'dante', count: 1, signal: null },
  ]);
  const device = deviceFromProduct({
    id: 9,
    name: 'Rack mixer',
    category: 'Video > Switchers',
    specs: { power_inlet: 'IEC_C13', connectors: ['sdi', { connector: 'xlr3', direction: 'in', count: 4, signal: 'audio' }] },
  });
  expect(device.attributes.power_inlet).toBe('iec_c13');
  expect(device.ports.map((p) => [p.direction, p.connector, p.channels, p.signal])).toEqual([
    ['in', 'sdi', 1, 'video'],
    ['out', 'sdi', 1, 'video'],
    ['in', 'xlr3', 4, 'audio'],
  ]);
  expect(connectorGroupsFromProduct({})).toEqual([]);
  const form = { name: '', ports: [], power_inlet: null, weight_kg: null, power_w: null };
  fillFormFromSpecs(form, { id: 3, name: 'Amp' }, { connector_groups: [{ connector: 'speakon', direction: 'out', count: 2 }], power_inlet: 'powercon', weight_kg: 12 });
  expect(form).toMatchObject({ name: 'Amp', power_inlet: 'powercon', weight_kg: 12, stockwire_product_id: '3' });
  expect(form.ports).toEqual([{ direction: 'out', connector: 'speakon', count: 2 }]);
});

test('a chain becomes a flow tree: a line of devices, with branches and separate roots where the chain has them', () => {
  const devices = [
    { id: 'a', name: 'Stagebox' },
    { id: 'b', name: 'Console' },
    { id: 'c', name: 'Amp' },
    { id: 'd', name: 'Spk' },
  ];
  const line = flowTree('Kick', [{ device_id: 'a', connector: 'XLR' }, { device_id: 'b' }], devices);
  expect(line).toHaveLength(1);
  expect(line[0]).toMatchObject({ label: 'Kick', kind: 'source' });
  expect(line[0].children[0]).toMatchObject({ label: 'Stagebox', connector: 'XLR' });
  expect(line[0].children[0].children[0].label).toBe('Console');

  const branching = flowTree('Main', [{ device_id: 'b' }, { device_id: 'c', parent_index: 0 }, { device_id: 'd', parent_index: 0 }], devices);
  expect(branching[0].children[0].children.map((n) => n.label)).toEqual(['Amp', 'Spk']);

  const roots = flowTree('Out', [{ device_id: 'a' }, { device_id: 'b' }], devices, { separateRoots: true });
  expect(roots[0].children.map((n) => n.label)).toEqual(['Stagebox', 'Console']);
  expect(flowTree('', [{ device_id: 'a' }], devices)[0].label).toBe('Stagebox');
});

test('a bus flow puts the bus first, soft-patch outputs next, and manual devices last', () => {
  const devices = [
    { id: 'box', name: 'AR2412' },
    { id: 'spk', name: 'DXR10' },
    { id: 'mixer', name: 'GLD-80', kind: 'mixer' },
  ];
  const isMixer = (d) => d.kind === 'mixer';
  // Out 1: a manual speaker hop is stored at position 0 (the soft-patch output hangs off it), and
  // GLD-80 is the soft-patched output. In the flow the bus is first, then the output, then the speaker.
  const out1Bus = { id: 'out1', name: 'Out 1', out_endpoints: [{ refs: [{ device_id: 'mixer', socket: 2 }] }] };
  const edges = [
    { attributes: { chain: 'out1', first_point: { position: 0 } } },
    { attributes: { chain: 'out1', position: 1, parent_id: 'root' } },
  ];
  const steps = [
    { device_id: 'spk', parent_index: null }, // manual hop at position 0
    { device_id: 'mixer', parent_index: 0 },  // soft-patch output
  ];
  const tree = busFlowTree(out1Bus, steps, devices, edges, isMixer);
  expect(tree).toHaveLength(1);
  expect(tree[0]).toMatchObject({ label: 'Out 1', kind: 'bus' });
  // GLD-80 (the output) is parallel off the bus; the manual DXR10 follows it, i.e. it is last.
  expect(tree[0].children.map((n) => n.label)).toEqual(['GLD-80']);
  expect(tree[0].children[0].children.map((n) => n.label)).toEqual(['DXR10']);

  // Main bus: two soft-patch outputs stay parallel, a speaker patched forward from one follows it.
  const mainBus = { id: 'main', name: 'Main', out_endpoints: [{ refs: [{ device_id: 'box', socket: 11 }] }, { refs: [{ device_id: 'box', socket: 9 }] }] };
  const mainEdges = [
    { attributes: { chain: 'main', first_point: { position: 0 } } },
    { attributes: { chain: 'main', position: 1 } },
    { attributes: { chain: 'main', position: 2 } },
  ];
  const mainSteps = [
    { device_id: 'box', parent_index: null },
    { device_id: 'box', parent_index: null },
    { device_id: 'spk', parent_index: 0 },
  ];
  const main = busFlowTree(mainBus, mainSteps, devices, mainEdges, isMixer);
  // one stagebox the bus leaves by twice is ONE box, naming both sockets; the link from the bus to
  // it (the dSnake) carries no socket label or connector
  expect(main[0].children.map((n) => n.label)).toEqual(['AR2412']);
  expect(main[0].children[0]).toMatchObject({ out_port: 'Out 11, Out 9', patch_label: '', connector: '' });
  expect(main[0].children[0].children.map((n) => n.label)).toEqual(['DXR10']);

  // A console/mixer root hop is dropped (console and bus are one strip).
  const mixerTree = busFlowTree(
    { id: 'main', name: 'Main', out_endpoints: [{ refs: [{ device_id: 'box', socket: 5 }] }] },
    [{ device_id: 'mixer', parent_index: null }, { device_id: 'box', parent_index: 0 }],
    devices,
    [{ attributes: { chain: 'main', first_point: {} } }],
    isMixer,
  );
  expect(mixerTree[0].label).toBe('Main');
  expect(mixerTree[0].children.map((n) => n.label)).toEqual(['AR2412']);
});

test('a bus flow spreads parentless devices one per soft-patch output', () => {
  const devices = [
    { id: 'stage', name: 'AR84-stage' },
    { id: 'zxa', name: 'ZXA1' },
  ];
  // Both soft-patch hooks are on the same stagebox (Out 1 and Out 2), as in a real AR84 patch.
  const bus = {
    id: 'choir',
    name: 'Choir',
    out_endpoints: [
      { refs: [{ device_id: 'stage', socket: 1 }] },
      { refs: [{ device_id: 'stage', socket: 2 }] },
    ],
  };
  const edges = [
    { attributes: { chain: 'choir', first_point: { position: 0 } } },
    { attributes: { chain: 'choir', position: 1 } },
    { attributes: { chain: 'choir', position: 2 } },
    { attributes: { chain: 'choir', position: 3 } },
  ];
  // Two manual devices with an empty "Från steg", followed by the two soft-patch steps.
  const steps = [
    { device_id: 'zxa', parent_index: null },
    { device_id: 'zxa', parent_index: null },
    { device_id: 'stage', parent_index: null },
    { device_id: 'stage', parent_index: null },
  ];
  const tree = busFlowTree(bus, steps, devices, edges);
  expect(tree).toHaveLength(1);
  expect(tree[0].label).toBe('Choir');
  const outputs = tree[0].children;
  // both outputs are on one stagebox: one box, with Out 1 and Out 2, feeding both ZXA1s
  expect(outputs.map((n) => n.label)).toEqual(['AR84-stage']);
  expect(outputs[0].out_port).toBe('Out 1, Out 2');
  expect(outputs[0].children.map((c) => c.label)).toEqual(['ZXA1', 'ZXA1']);

  // on two different devices each output still gets its own parentless device
  const twoBoxes = {
    ...bus,
    out_endpoints: [{ refs: [{ device_id: 'stage', socket: 1 }] }, { refs: [{ device_id: 'zxa', socket: 2 }] }],
  };
  const spread = busFlowTree(twoBoxes, [
    { device_id: 'stage', parent_index: null },
    { device_id: 'zxa', parent_index: null },
  ], devices, edges);
  expect(spread[0].children.map((n) => n.label)).toEqual(['AR84-stage', 'ZXA1']);
});

test('a bus chain editor hides only a console feed, locks soft-patch outputs, and keeps manual hops visible', () => {
  const devices = [
    { id: 'mixer', name: 'GLD-80', kind: 'mixer' },
    { id: 'box', name: 'AR2412' },
    { id: 'spk', name: 'DXR10' },
  ];
  const isMixer = (d) => d.kind === 'mixer';
  const edges = [
    { attributes: { chain: 'main', first_point: { position: 0 } } },
    { attributes: { chain: 'main', position: 1, parent_id: 'root' } },
    { attributes: { chain: 'main', position: 2, parent_id: 'root' } },
  ];
  const steps = [
    { device_id: 'mixer', parent_index: null }, // console feed -> hidden
    { device_id: 'box', parent_index: 0 },       // soft-patch output -> badged
    { device_id: 'spk', parent_index: 0 },       // manual step -> visible + editable
  ];
  const bus = {
    id: 'main', name: 'Main',
    out_endpoints: [{ refs: [{ device_id: 'box', port_id: 'out-xlr3', socket: 5 }] }],
  };
  const editorSteps = busChainEditorSteps(bus, steps, edges, devices, isMixer);
  expect(editorSteps.map((s) => s.hidden)).toEqual([true, false, false]);
  expect(editorSteps.map((s) => s.softPatched)).toEqual([false, true, false]);
  // Saving sends every step back unchanged: position and parent_index are not rewired.
  expect(editorSteps[1]).toMatchObject({ device_id: 'box', parent_index: 0 });
  expect(editorSteps[2]).toMatchObject({ device_id: 'spk', parent_index: 0 });

  // A manual hop stored at position 0 (e.g. DXR10 on Out 1) is NOT hidden — it must be editable.
  const manualRootSteps = [
    { device_id: 'spk', parent_index: null },
    { device_id: 'box', parent_index: 0 },
  ];
  const out1Bus = { id: 'out1', name: 'Out 1', out_endpoints: [{ refs: [{ device_id: 'box', socket: 5 }] }] };
  const out1Editor = busChainEditorSteps(out1Bus, manualRootSteps, edges, devices, isMixer);
  expect(out1Editor.map((s) => s.hidden)).toEqual([false, false]);
  expect(out1Editor.map((s) => s.softPatched)).toEqual([false, true]);
});

test('a bus patched to the console own ports keeps the console in the flow and labels the sockets', () => {
  const devices = [{ id: 'gld', name: 'GLD-80', kind: 'mixer' }];
  const isMixer = (d) => d.kind === 'mixer';
  // Out 2 -> GLD-80 sockets 3-4 (XLR) and socket 2 (Dante, L). The backend stores ONE root point that
  // is both the console hop and the soft-patch output; it must not be dropped from the flow.
  const bus = {
    id: 'out2', name: 'Out 2',
    out_endpoints: [
      { refs: [{ device_id: 'gld', port_id: 'out-xlr3', socket: 3 }, { device_id: 'gld', port_id: 'out-xlr3', socket: 4 }] },
      { refs: [{ device_id: 'gld', port_id: 'out-dante', socket: 2 }], side: 'L' },
    ],
  };
  const edges = [{ attributes: { chain: 'out2', first_point: { position: 0 } } }];
  const steps = [{ device_id: 'gld', parent_index: null }];
  const tree = busFlowTree(bus, steps, devices, edges, isMixer);
  expect(tree[0]).toMatchObject({ label: 'Out 2', kind: 'bus' });
  // The console output is kept as a child of the bus, not dropped, and shows the patched sockets.
  expect(tree[0].children.map((n) => n.label)).toEqual(['GLD-80']);
  expect(tree[0].children[0]).toMatchObject({ out_port: 'Out 3–4, Out 2 (L)', patch_label: '' });

  // The editor keeps it visible, badged as the soft patch (editable, #263), and shows the sockets.
  const editor = busChainEditorSteps(bus, steps, edges, devices, isMixer);
  expect(editor[0]).toMatchObject({ hidden: false, softPatched: true });
  expect(editor[0].patch_label).toBe('Out 3–4 · Out 2 (L)');
  expect(busPatchLabel(bus)).toBe('Out 3–4 · Out 2 (L)');
});

test('a soft-patched bus step with no stored out socket shows the endpoint socket in the editor', () => {
  const devices = [{ id: 'box', name: 'AR2412' }];
  const bus = {
    id: 'main',
    name: 'Main',
    out_endpoints: [{ refs: [{ device_id: 'box', port_id: 'out-xlr3', socket: 9 }, { device_id: 'box', port_id: 'out-xlr3', socket: 10 }] }],
  };
  const [step] = busChainEditorSteps(bus, [{ device_id: 'box', parent_index: null, out_port: '', out_socket: null }], [], devices);
  expect(step).toMatchObject({ softPatched: true, out_port: 'out-xlr3', out_socket: 9 });
  // the step stands for the whole stereo pair: its first socket, its width and its sockets, and the
  // endpoint id the save sends so moving the pair moves the soft patch
  expect(step).toMatchObject({ out_span: 2, endpoint_sockets: [9, 10] });
  // a hop stored on the R of the pair (10) reads as that pair, not as a pair 10-11
  const [onR] = busChainEditorSteps(bus, [{ device_id: 'box', parent_index: null, out_port: 'out-xlr3', out_socket: 10 }], [], devices);
  expect(onR).toMatchObject({ out_socket: 9, out_span: 2 });
});

test('two soft-patched hops on one box each stand for their own pair, and a one-sided endpoint is one socket', () => {
  const devices = [{ id: 'box', name: 'AR2412' }];
  const ref = (socket: number) => ({ device_id: 'box', port_id: 'out-xlr3', socket });
  const bus = {
    id: 'k',
    out_endpoints: [{ id: 'a', refs: [ref(11), ref(12)] }, { id: 'b', refs: [ref(9), ref(10)] }, { id: 'c', side: 'R', refs: [ref(20)] }],
  };
  const steps = busChainEditorSteps(
    bus,
    [
      { device_id: 'box', parent_index: null, out_port: 'out-xlr3', out_socket: 11 },
      { device_id: 'box', parent_index: null, out_port: 'out-xlr3', out_socket: 9 },
      { device_id: 'box', parent_index: null, out_port: '', out_socket: null },
    ],
    [],
    devices,
  );
  expect(steps.map((s) => [s.endpoint_id, s.out_socket, s.out_span])).toEqual([
    ['a', 11, 2],
    ['b', 9, 2],
    ['c', 20, 1],
  ]);
});

test('a device signal flow includes each matching channel route without unrelated graph edges', () => {
  const devices = [
    { id: 'mic-1', name: 'Mic 1', kind: 'mic' },
    { id: 'mic-2', name: 'Mic 2', kind: 'mic' },
    { id: 'stagebox', name: 'Stagebox', kind: 'stagebox' },
    { id: 'channel-1', name: 'Ch 1', kind: 'channel', attributes: { source_device_id: 'mic-1' } },
    { id: 'channel-2', name: 'Ch 2', kind: 'channel', attributes: { source_device_id: 'mic-2' } },
    { id: 'wedge', name: 'Wedge', kind: 'speaker' },
  ];
  const edges = [
    {
      src_device_id: 'mic-1',
      src_port: 'out',
      dst_device_id: 'stagebox',
      dst_port: 'in',
      signal: 'audio',
    },
    {
      src_device_id: 'stagebox',
      dst_device_id: 'channel-1',
      attributes: { chain: 'channel-1', position: 0, patch_label: 'Vocal 1', connector: 'XLR3' },
    },
    {
      src_device_id: 'mic-2',
      dst_device_id: 'stagebox',
      signal: 'audio',
    },
    {
      src_device_id: 'stagebox',
      dst_device_id: 'channel-2',
      attributes: { chain: 'channel-2', position: 0, patch_label: 'Vocal 2' },
    },
    {
      src_device_id: 'stagebox',
      src_port: 'out',
      dst_device_id: 'wedge',
      attributes: { patch_label: 'Unrelated cable' },
    },
  ];

  const flows = channelFlowsForDevice('stagebox', devices, edges);
  const labels = (nodes) => nodes.flatMap((node) => [node.label, ...labels(node.children || [])]);
  expect(flows.map(({ channel }) => channel.id)).toEqual(['channel-1', 'channel-2']);
  expect(labels(flows.flatMap(({ routes }) => routes))).toEqual([
    'Mic 1',
    'Stagebox',
    'Ch 1',
    'Mic 2',
    'Stagebox',
    'Ch 2',
  ]);
  expect(labels(flows.flatMap(({ routes }) => routes))).not.toContain('Wedge');
  expect(flows[0].routes[0].children[0].patch_label).toBe('Vocal 1');
});

test('the lead a device needs follows its power inlet and the outlet it is plugged into', () => {
  expect(powerInletLabel(undefined)).toBe('IEC C13');
  expect(powerInletLabel('attached_schuko')).toBe('Attached cable, Schuko');
  expect(cableFor('', 'Schuko 16 A')).toBe('IEC C13 → Schuko 16 A');
  expect(cableFor('none', 'Schuko 16 A')).toBe('');
  expect(cableFor('attached_schuko', 'Schuko 16 A')).toBe('Fixed cable (Schuko)');
  expect(cableFor('attached_schuko', 'powerCON 20 A')).toBe('Fixed Schuko → powerCON 20 A');
  expect(cableFor('powercon', 'powerCON 20 A')).toBe('powerCON → powerCON 20 A');
});

test('API errors become readable text: strings, validation lists, objects and a fallback', () => {
  const err = (detail: unknown, status = 422) => ({ response: { status, data: { detail } }, message: 'Request failed' });
  expect(apiErrorText(err('Power group not found'))).toBe('Power group not found');
  expect(apiErrorText(err([{ msg: 'Input should be greater than 0' }, { msg: 'Field required' }]))).toBe(
    'Input should be greater than 0; Field required',
  );
  expect(apiErrorText(err({ message: 'Revision moved on' }, 409))).toBe('Revision moved on');
  expect(apiErrorText(err({ code: 'invalid_connection', issues: [{ message: 'not an input' }] }))).toBe('not an input');
  expect(apiErrorText(err(undefined, 502))).toContain('Stockwire');
  expect(apiErrorText(new Error('Network Error'))).toBe('Network Error');
  expect(apiErrorText({}, 'fallback')).toBe('fallback');
});

test('speakers carry coverage defaults and the output points of every chain can be linked', () => {
  const main = GEAR_ELEMENTS.find((g) => g.type === 'speaker_main')!;
  expect([main.coverageAngle, main.coverageDistance, main.rotation]).toEqual([90, 30, 180]);
  expect(isSpeakerType('monitor')).toBe(true);
  expect(isSpeakerType('camera')).toBe(false);
  expect(GEAR_ELEMENTS.find((g) => g.type === 'camera')).toMatchObject({ deviceType: 'camera', createDevice: true });

  const devices = [
    { id: 'o1', kind: 'output', name: 'Main' },
    { id: 'a', name: 'Console' },
    { id: 'b', name: 'Amp' },
  ];
  const edges = [
    { src_device_id: 'a', dst_device_id: 'o1', attributes: { chain: 'o1', first_point: { point_id: 'p0', connector: 'XLR' } } },
    { src_device_id: 'o1', dst_device_id: 'b', attributes: { chain: 'o1', point_id: 'p1', patch_label: 'Out 3' } },
    { src_device_id: 'a', dst_device_id: 'b', attributes: { chain: 'other', point_id: 'x' } },
  ];
  expect(outputPointOptions(devices, edges)).toEqual([
    { value: 'p0', label: 'Main · XLR · Console' },
    { value: 'p1', label: 'Main · Out 3 · Amp' },
  ]);
});

const chan = (id: string, n: number, name: string, extra: Record<string, unknown> = {}) => ({
  id,
  name,
  kind: 'channel',
  attributes: { channel_number: n, ...extra },
});

test('stereo pairing links a channel with its odd/even neighbour and labels the legs L and R', () => {
  const odd = chan('a', 3, 'Keys');
  const plan = stereoPairPlan(odd, [odd, chan('b', 4, '')], true);
  expect(plan.partnerNumber).toBe(4);
  expect(plan.main.name).toBe('Keys L');
  expect(plan.partnerChanges?.name).toBe('Keys R');
  expect(plan.partnerChanges?.attributes.stereo_channel).toBe(3);

  const even = chan('b', 4, 'Keys');
  const lowerPartner = stereoPairPlan(even, [chan('a', 3, ''), even], true);
  expect(lowerPartner.partnerNumber).toBe(3);
  expect(lowerPartner.main.name).toBe('Keys R');
});

test('stereo pairing makes a missing partner, does not copy the preamp and never stacks suffixes', () => {
  const main = chan('a', 1, 'Piano L', { input_type: 'di', connector: 'xlr', phantom_power: true });
  const plan = stereoPairPlan(main, [main], true);
  expect(plan.partnerCreate).toMatchObject({
    channel_number: 2,
    source_label: 'Piano R',
    stereo: true,
    stereo_channel: 1,
  });
  // each leg is its own preamp: input type, connector and +48V are not copied to the partner
  expect(plan.partnerCreate).not.toHaveProperty('phantom_power');
  expect(plan.partnerCreate).not.toHaveProperty('input_type');
  expect(plan.main.name).toBe('Piano L');
});

test('unpairing clears both legs and stereoView reads the L/R side and neighbour', () => {
  const a = chan('a', 1, 'X L', { stereo: true, stereo_channel: 2 });
  const b = chan('b', 2, 'X R', { stereo: true, stereo_channel: 1 });
  const off = stereoPairPlan(a, [a, b], false);
  expect(off.main.attributes).toEqual({ stereo: false, stereo_channel: null });
  expect(off.partnerChanges?.attributes).toEqual({ stereo: false, stereo_channel: null });
  expect(stereoView(a, [a, b])).toMatchObject({ linked: true, isL: true, top: true });
  expect(stereoView(b, [a, b])).toMatchObject({ linked: true, isL: false, bottom: true });
  expect(stereoView(chan('c', 5, '', { stereo: true, stereo_channel: 6 }), [a, b]).linked).toBe(false);
});

test('a mixer fills the list with the empty inputs and output channels it is missing, and never removes', () => {
  expect(mixerSpecsOf({ specs: { inputs: 32, outputs: 16 } })).toEqual({ inputs: 32, buses: 16 });
  expect(mixerSpecsOf({ specs: { sb_inputs: 8 } })).toEqual({ inputs: 8, buses: null });
  expect(mixerSpecsOf(null)).toEqual({ inputs: null, buses: null });

  const channels = [chan('a', 1, 'Kick'), chan('b', 5, 'Snare')];
  const outputs = [
    { id: 'o1', attributes: { mode: 'stereo' } },
    { id: 'o2', attributes: { mode: 'mono' } },
  ];
  const add = mixerSlotsToAdd(channels, outputs, 4, 6);
  // two inputs exist, so two more are added after the highest number
  expect(add.channels.map((c) => c.channel_number)).toEqual([6, 7]);
  // a stereo bus is two outputs: 2 + 1 used, so three more mono outputs reach 6
  expect(add.outputs.map((o) => o.name)).toEqual(['Out 3', 'Out 4', 'Out 5']);
  const none = mixerSlotsToAdd(channels, outputs, 1, 1);
  expect([none.channels.length, none.outputs.length]).toEqual([0, 0]);
});

test('port usage counts channels on a channel port and connections on a plain one', () => {
  const box = {
    id: 'box',
    ports: [
      { id: 'in1', direction: 'in', connector: 'xlr3', channels: 8 },
      { id: 'out1', direction: 'out', connector: 'cat6', max_connections: 2 },
      { id: 'out2', direction: 'out', connector: 'speakon' },
    ],
  };
  const edges = [
    { src_device_id: 'mic', src_port: 'o', dst_device_id: 'box', dst_port: 'in1', channels: 3 },
    { src_device_id: 'mic2', src_port: 'o', dst_device_id: 'box', dst_port: 'in1' },
    { src_device_id: 'box', src_port: 'out1', dst_device_id: 'a', dst_port: 'i' },
    { src_device_id: 'box', src_port: 'out1', dst_device_id: 'b', dst_port: 'i' },
    { src_device_id: 'x', src_port: 'out1', dst_device_id: 'y', dst_port: 'i' },
  ];
  expect(portUsage(box, edges)).toEqual([
    { id: 'in1', direction: 'in', connector: 'xlr3', capacity: 8, used: 4 },
    { id: 'out1', direction: 'out', connector: 'cat6', capacity: 2, used: 2 },
    { id: 'out2', direction: 'out', connector: 'speakon', capacity: 1, used: 0 },
  ]);
  expect(portUsage(null, edges)).toEqual([]);
});

test('the weight and power hints say whether the value comes from Stockwire or was typed in', () => {
  const eff = { weight_kg_effective: 14, weight_source: 'stockwire', power_watts_effective: 60, power_source: 'manual' };
  expect(physicalHintKey(eff, 'weight_kg_effective', 'weight_source')).toEqual({ key: 'devices.stockwireInUse', value: 14 });
  expect(physicalHintKey(eff, 'power_watts_effective', 'power_source')).toEqual({ key: 'devices.manualInUse' });
  expect(physicalHintKey(null, 'weight_kg_effective', 'weight_source')).toEqual({ key: 'devices.notSet' });
});

test('the devices of a chain come back in order and skip steps whose device is gone', () => {
  const channel = { id: 'ch' };
  const devices = [{ id: 'a', name: 'Box' }, { id: 'b', name: 'Desk' }];
  const edges = [
    { dst_device_id: 'b', attributes: { chain: 'ch', position: 1 } },
    { src_device_id: 'a', dst_device_id: 'x', attributes: { chain: 'ch', first_point: { position: 0 } } },
    { dst_device_id: 'gone', attributes: { chain: 'ch', position: 2 } },
    { dst_device_id: 'a', attributes: { chain: 'other', position: 0 } },
  ];
  expect(chainDevices(channel, edges, devices).map((d) => d.name)).toEqual(['Box', 'Desk']);
});

test('a replaced source device is removed only when nothing else uses it', () => {
  const devices = [
    { id: 'ch', attributes: { source_device_id: 'mic' } },
    { id: 'mic', attributes: {} },
    { id: 'ch2', attributes: { source_device_id: 'shared' } },
    { id: 'shared', attributes: {} },
  ];
  expect(isOrphanedBySource('mic', 'ch', devices, [])).toBe(true);
  // another channel names it as its source too
  expect(isOrphanedBySource('shared', 'ch', devices, [])).toBe(false);
  // patched into a chain or linked on the plot
  expect(isOrphanedBySource('mic', 'ch', devices, [{ src_device_id: 'x', dst_device_id: 'mic' }])).toBe(false);
});

test('a mixer imported from Stockwire patches the graph with real in/out ports (GLD-80 regression)', async () => {
  const { mixerGraphPorts, connectorGroupsFromProduct } = await import('../../src/utils/workspace');
  const product = {
    specs: {
      connectors: [
        { connector: 'xlr3', direction: 'in', count: 4, signal: 'audio' },
        { connector: 'xlr3', direction: 'out', count: 4, signal: 'audio' },
        { connector: 'ethercon', direction: 'both', count: 2, signal: 'audio' },
        { connector: 'dsnake', direction: 'both', count: 1, signal: 'audio' },
      ],
    },
  };
  const ports = mixerGraphPorts(connectorGroupsFromProduct(product), [{ id: 'power', direction: 'in', signal: 'power' }]);
  // every port has an id and only the directions the graph accepts; 'both' became in + out
  expect(ports.every((p) => p.id && (p.direction === 'in' || p.direction === 'out'))).toBe(true);
  expect(ports.map((p) => p.id)).toEqual([
    'in-xlr3', 'out-xlr3', 'in-ethercon', 'out-ethercon', 'in-dsnake', 'out-dsnake', 'power',
  ]);
  expect(mixerGraphPorts([], [])).toEqual([]);
});

test('a fader layout draft is the whole layout: a strip may sit on several faders, blanks are absent', async () => {
  const { applyFaderChoice, faderDraftFromMap } = await import('../../src/utils/workspace');
  let draft = applyFaderChoice({}, '1:A:1', 'c1');
  expect(draft).toEqual({ '1:A:1': 'c1' });
  // choosing c1 on another fader ADDS a placement: its first one stays
  draft = applyFaderChoice(draft, '2:B:3', 'c1');
  expect(draft).toEqual({ '1:A:1': 'c1', '2:B:3': 'c1' });
  // 'empty' and null both leave that fader blank (an absent slot); other faders are untouched
  draft = applyFaderChoice(draft, '1:A:2', 'c2');
  expect(applyFaderChoice(draft, '1:A:2', 'empty')).toEqual({ '1:A:1': 'c1', '2:B:3': 'c1' });
  expect(applyFaderChoice(draft, '1:A:2', null)).toEqual({ '1:A:1': 'c1', '2:B:3': 'c1' });
  // taking over: the draft a loaded map starts from is EVERY placed cell, stored layout or the
  // live starting point, so the first edit stores the whole map and nothing disappears
  const start = {
    custom: false,
    layers: [{ banks: [{ strips: [
      { slot: '1:A:1', pinned: false, kind: 'input', id: 'c1' },
      { slot: '1:A:2', pinned: false, kind: 'input', id: 'c2' },
      { slot: '1:A:3', pinned: false, kind: 'empty', id: null },
    ] }] }],
  };
  expect(faderDraftFromMap(start)).toEqual({ '1:A:1': 'c1', '1:A:2': 'c2' });
  const edited = applyFaderChoice(faderDraftFromMap(start), '1:A:3', 'c1');
  expect(edited).toEqual({ '1:A:1': 'c1', '1:A:2': 'c2', '1:A:3': 'c1' });
  expect(faderDraftFromMap({ ...start, custom: true })).toEqual({ '1:A:1': 'c1', '1:A:2': 'c2' });
  expect(faderDraftFromMap(null)).toEqual({});
});

test('stereoView reads the console link and the partner copy no longer shares the preamp', async () => {
  const { stereoView, stereoPairPlan } = await import('../../src/utils/workspace');
  const a = { id: 'a', attributes: { channel_number: 1, is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'b' } };
  const b = { id: 'b', attributes: { channel_number: 2, is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'a' } };
  expect(stereoView(a, [a, b])).toMatchObject({ linked: true, isL: true, partner: 2, top: true });
  expect(stereoView(b, [a, b])).toMatchObject({ linked: true, isL: false, partner: 1, bottom: true });
  const plan = stereoPairPlan({ id: 'x', name: 'Keys', attributes: { channel_number: 3, phantom_power: true, input_type: 'di' } }, [], true);
  expect(plan.partnerCreate.phantom_power).toBeUndefined();
  expect(plan.partnerCreate.input_type).toBeUndefined();
});

// A fader map as the API returns it: layer 1, bank A, four faders; c1, c2 and fx-r placed, one blank.
const faderMap = {
  custom: true,
  strips: [
    { id: 'c1', kind: 'input' },
    { id: 'c2', kind: 'input' },
    { id: 'c3', kind: 'input' },
    { id: 'fx-r', kind: 'fx' },
    { id: 'fx-h', kind: 'fx', hidden: true },
  ],
  layers: [
    {
      layer: 1,
      banks: [
        {
          id: 'A',
          strips: [
            { slot: '1:A:1', fader: 1, id: 'c1', kind: 'input', pinned: true },
            { slot: '1:A:2', fader: 2, id: 'c2', kind: 'input', pinned: true },
            { slot: '1:A:3', fader: 3, id: null, kind: 'empty', pinned: false },
            { slot: '1:A:4', fader: 4, id: 'fx-r', kind: 'fx', pinned: true },
          ],
        },
      ],
    },
  ],
};

test('dragging a fader strip onto an empty fader moves it and leaves its other placements alone', async () => {
  const { moveFaderStrip } = await import('../../src/utils/workspace');
  const full = { '1:A:1': 'c1', '1:A:2': 'c2', '1:A:4': 'fx-r' };
  const next = moveFaderStrip(full, faderMap, { slot: '1:A:1' }, '1:A:3');
  expect(next).toEqual({ '1:A:3': 'c1', '1:A:2': 'c2', '1:A:4': 'fx-r' });
  // moving onto an occupied fader swaps: c2 takes the fader c1 came from
  expect(moveFaderStrip(next, faderMap, { slot: '1:A:3' }, '1:A:2')).toEqual({
    '1:A:2': 'c1',
    '1:A:3': 'c2',
    '1:A:4': 'fx-r',
  });
});

test('from the tray a strip is added; what it displaces becomes unplaced, nothing refills the gap', async () => {
  const { moveFaderStrip, unplacedStrips } = await import('../../src/utils/workspace');
  const full = { '1:A:1': 'c1', '1:A:2': 'c2' };
  // c3 dropped on c2's fader: c2 loses that placement and is unplaced (it is not re-filled anywhere)
  const next = moveFaderStrip(full, faderMap, { strip: 'c3' }, '1:A:2');
  expect(next).toEqual({ '1:A:1': 'c1', '1:A:2': 'c3' });
  expect(unplacedStrips(next, faderMap).map((x) => x.id)).toEqual(['c2', 'fx-r']);
  // dragged from the tray, a strip already placed is ADDED again (it now sits on two faders)
  expect(moveFaderStrip({ '1:A:2': 'c1' }, faderMap, { strip: 'c1' }, '1:A:3')).toEqual({ '1:A:2': 'c1', '1:A:3': 'c1' });
  // dropping a strip on the fader it already holds changes nothing
  const same = { '1:A:2': 'c1' };
  expect(moveFaderStrip(same, faderMap, { strip: 'c1' }, '1:A:2')).toBe(same);
});

test('fader drag edge cases: same slot, blank cell, and the tray drop', async () => {
  const { moveFaderStrip, unpinFaderStrip } = await import('../../src/utils/workspace');
  const draft = { '1:A:4': 'fx-r', '1:A:1': 'c1' };
  expect(moveFaderStrip(draft, faderMap, { slot: '1:A:1' }, '1:A:1')).toBe(draft);
  expect(moveFaderStrip(draft, faderMap, { slot: '1:A:3' }, '1:A:1')).toBe(draft); // blank: nothing to move
  // tray drop takes a dragged cell off ITS fader only; by id it removes every placement
  expect(unpinFaderStrip(draft, faderMap, { slot: '1:A:4' })).toEqual({ '1:A:1': 'c1' });
  expect(unpinFaderStrip(draft, faderMap, { strip: 'fx-r' })).toEqual({ '1:A:1': 'c1' });
  expect(unpinFaderStrip(draft, faderMap, { strip: 'c2' })).toEqual(draft);
});

test('the same strip on several faders, removing a placement leaves a blank, and unplaced counts', async () => {
  const { moveFaderStrip, removeFaderPlacement, stripPlacements, unpinFaderStrip, unplacedStrips } = await import('../../src/utils/workspace');
  const one = { '1:A:1': 'c1' };
  // copy (Alt/Ctrl drag): c1 stays on fader 1 and also lands on 3
  const copied = moveFaderStrip(one, faderMap, { slot: '1:A:1' }, '1:A:3', { copy: true });
  expect(copied).toEqual({ '1:A:1': 'c1', '1:A:3': 'c1' });
  // a plain drag moves it instead
  expect(moveFaderStrip(one, faderMap, { slot: '1:A:1' }, '1:A:3')).toEqual({ '1:A:3': 'c1' });
  // two placements, remove one (the cell menu): the other stays, the removed fader is blank
  expect(removeFaderPlacement(copied, faderMap, '1:A:3')).toEqual({ '1:A:1': 'c1' });
  expect(unpinFaderStrip(copied, faderMap, { slot: '1:A:1' })).toEqual({ '1:A:3': 'c1' });
  // removing the only placement leaves the strip unplaced; it does not come back anywhere
  const bare = removeFaderPlacement({ '1:A:2': 'c2' }, faderMap, '1:A:2');
  expect(bare).toEqual({});
  expect(stripPlacements(bare, faderMap, 'c2')).toEqual([]);
  expect(removeFaderPlacement({}, faderMap, '1:A:3')).toEqual({}); // a blank fader stays as it is
  // placements come from the draft while editing, from the saved map when there is no draft
  expect(stripPlacements(copied, faderMap, 'c1').map((p) => p.slot)).toEqual(['1:A:1', '1:A:3']);
  expect(stripPlacements(null, faderMap, 'c2').map((p) => p.slot)).toEqual(['1:A:2']);
  expect(stripPlacements({}, faderMap, 'c2')).toEqual([]);
  expect(stripPlacements(null, faderMap, 'nobody')).toEqual([]);
  // unplaced = strips on no fader, hidden built-in FX not counted
  expect(unplacedStrips(null, faderMap).map((x) => x.id)).toEqual(['c3']);
  expect(unplacedStrips({ '1:A:1': 'c1' }, faderMap).map((x) => x.id)).toEqual(['c2', 'c3', 'fx-r']);
});

test('stereo pair tiles follow the console pairing rule, states and ranges', async () => {
  const { stereoPairTiles, tilesInRange } = await import('../../src/utils/workspace');
  const ch = (n, extra = {}) => ({ id: `c${n}`, channel_number: n, source_label: `S${n}`, ...extra });
  const channels = [
    ch(1, { is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'c2' }),
    ch(2, { is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'c1' }),
    ch(3),
    // 5-6 is a linked pair too
    ch(5, { is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'c6' }),
    ch(6, { is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'c5' }),
  ];
  const tiles = stereoPairTiles(channels, { input_pairing: 'odd_even', dsp_inputs: { mono: 8 } });
  expect(tiles.map((t) => [t.label, t.state])).toEqual([
    ['1–2', 'linked'],
    ['3–4', 'free'],
    ['5–6', 'linked'],
    ['7–8', 'free'],
  ]);
  // channel 4 does not exist yet: the tile is free and says what linking creates
  expect(tiles[1].missing).toEqual([4]);
  expect(tiles[0].missing).toEqual([]);
  // the console's mono input count limits the grid; without a profile the highest channel does
  // (a linked pair beyond that limit stays visible so it can still be unlinked)
  expect(stereoPairTiles(channels, { dsp_inputs: { mono: 4 } }).map((t) => t.label)).toEqual(['1–2', '3–4', '5–6']);
  expect(stereoPairTiles([ch(1), ch(2), ch(3), ch(4), ch(5), ch(6)], { dsp_inputs: { mono: 4 } }).map((t) => t.label)).toEqual(['1–2', '3–4']);
  expect(stereoPairTiles(channels, null).map((t) => t.label)).toEqual(['1–2', '3–4', '5–6']);
  expect(stereoPairTiles([], null)).toEqual([]);
  // a leg linked to a different channel blocks the tile
  const blocked = stereoPairTiles(
    [ch(1), ch(2, { is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'c3' }), ch(3, { is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'c2' })],
    { input_pairing: 'adjacent', dsp_inputs: { mono: 4 } },
  );
  expect(blocked.find((t) => t.label === '1–2').state).toBe('blocked');
  // the unaligned linked pair still has its own tile (adjacent pairing)
  expect(blocked.map((t) => t.label)).toContain('2–3');
  // the names under the numbers: a pair with one base name reads "<base> L/R", two different
  // channels "A · B", a missing leg shows only the one that exists
  const named = stereoPairTiles(
    [
      { id: 'a', channel_number: 1, source_label: 'Drums L', is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'b' },
      { id: 'b', channel_number: 2, source_label: 'Drums R', is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'a' },
      { id: 'c', channel_number: 3, source_label: 'Kick' },
      { id: 'd', channel_number: 4, source_label: 'Snare' },
      { id: 'e', channel_number: 5, source_label: 'Keys' },
    ],
    { dsp_inputs: { mono: 8 } },
  );
  expect(named.map((t) => t.caption)).toEqual(['Drums L/R', 'Kick · Snare', 'Keys', '']);
  expect(named[0].names).toEqual(['Drums L', 'Drums R']);
  expect(named[0].captionTitle).toBe('Ch 1 Drums L · Ch 2 Drums R');
  expect(named[2].captionTitle).toBe('Ch 5 Keys · Ch 6 +');
  expect(named[3].captionTitle).toBe('Ch 7 + · Ch 8 +');
  // ranges: both legs must be inside
  expect(tilesInRange(tiles, '1-4').map((t) => t.label)).toEqual(['1–2', '3–4']);
  expect(tilesInRange(tiles, '1-3').map((t) => t.label)).toEqual(['1–2']);
  expect(tilesInRange(tiles, '3-4, 7-8').map((t) => t.label)).toEqual(['3–4', '7–8']);
  expect(tilesInRange(tiles, 'junk')).toEqual([]);
});

test('importing a bus-pool mixer adds inputs but no pre-made buses; other mixers keep the old padding', async () => {
  const { mixerImportPlan } = await import('../../src/utils/workspace');
  const pool = { profile: { dsp_inputs: { mono: 44 }, bus_pool: { total_slots: 30 } } };
  const channels = [{ attributes: { channel_number: 1 } }];
  const plan = mixerImportPlan(channels, [], { inputs: 48, buses: 20 }, pool);
  expect(plan.busPool).toBe(true);
  expect(plan.slots).toBe(30);
  expect(plan.outputs).toEqual([]);
  expect(plan.channels).toHaveLength(43); // up to 44 DSP mono strips, not the flat 48
  expect(plan.channels[0]).toEqual({ channel_number: 2 });
  // a GLD also has two native stereo inputs, added after the 44 mono strips as ST 1 / ST 2; each
  // takes two channel numbers (ST 1 = 45/46, ST 2 = 47/48) but stays one row
  const gld = { profile: { dsp_inputs: { mono: 44, stereo: 2 }, bus_pool: { total_slots: 30 } } };
  const withStereo = mixerImportPlan([], [], { inputs: 48, buses: 20 }, gld);
  expect(withStereo.channels).toHaveLength(46);
  expect(withStereo.channels.slice(44)).toEqual([
    { channel_number: 45, source_label: 'ST 1', stereo: true },
    { channel_number: 47, source_label: 'ST 2', stereo: true },
  ]);
  // an existing native stereo strip (even renamed) is not made twice
  const renamed = [{ attributes: { channel_number: 45, stereo: true, source_label: 'Playback' } }];
  const again = mixerImportPlan(renamed, [], { inputs: 48, buses: 20 }, gld);
  expect(again.channels.filter((c) => c.stereo)).toEqual([{ channel_number: 47, source_label: 'ST 2', stereo: true }]);
  // no mono count stated: fall back to the typed/flat input count
  expect(mixerImportPlan([], [], { inputs: 16, buses: 4 }, { profile: { bus_pool: { total_slots: 8 } } }).channels).toHaveLength(16);
  // no specs.mixer (422) or a simple profile: the old flat padding, buses included
  for (const summary of [null, { profile: { bus_pool: null } }]) {
    const old = mixerImportPlan([], [], { inputs: 8, buses: 3 }, summary);
    expect(old.busPool).toBe(false);
    expect(old.channels).toHaveLength(8);
    expect(old.outputs.map((o) => o.mode)).toEqual(['mono', 'mono', 'mono']);
  }
});

test('importing a fixed-routing console (CQ-18T) creates mono strips, native stereo strips after them, and its fixed buses', async () => {
  const { mixerImportPlan } = await import('../../src/utils/workspace');
  const cq = {
    profile: {
      dsp_inputs: { mono: 16, stereo: 3 },
      bus_pool: null,
      // flat want.* is 0/0 here: the product only carries the structured specs.mixer block
      fixed_buses: { aux_mono: 4, aux_stereo: 2, groups: 0, matrix: 0, main: 1, fx_sends: 2 },
    },
  };
  const plan = mixerImportPlan([], [], { inputs: 0, buses: 0 }, cq);
  expect(plan.busPool).toBe(false);
  expect(plan.channels).toHaveLength(19);
  expect(plan.channels[15]).toEqual({ channel_number: 16 });
  // one strip per stereo input, numbered after the mono ones at two numbers each (17/18, 19/20,
  // 21/22), named ST 1.., already stereo
  expect(plan.channels.slice(16)).toEqual([
    { channel_number: 17, source_label: 'ST 1', stereo: true },
    { channel_number: 19, source_label: 'ST 2', stereo: true },
    { channel_number: 21, source_label: 'ST 3', stereo: true },
  ]);
  expect(plan.outputs.map((o) => [o.name, o.mode, o.role])).toEqual([
    ['Aux 1', 'mono', 'aux'],
    ['Aux 2', 'mono', 'aux'],
    ['Aux 3', 'mono', 'aux'],
    ['Aux 4', 'mono', 'aux'],
    ['Aux 5', 'stereo', 'aux'],
    ['Aux 6', 'stereo', 'aux'],
    ['Main', 'stereo', 'main'],
    ['FX Send 1', 'mono', 'fx_send'],
    ['FX Send 2', 'mono', 'fx_send'],
  ]);

  // re-running is add-only: a renamed stereo strip is still found, nothing is duplicated
  const channels = [
    ...Array.from({ length: 16 }, (_, i) => ({ attributes: { channel_number: i + 1 } })),
    { attributes: { channel_number: 17, stereo: true, source_label: 'Playback' } },
  ];
  const outputs = plan.outputs.map((o) => ({ attributes: { mode: o.mode, role: o.role } }));
  const again = mixerImportPlan(channels, outputs, { inputs: 0, buses: 0 }, cq);
  expect(again.outputs).toEqual([]);
  expect(again.channels).toEqual([
    { channel_number: 19, source_label: 'ST 2', stereo: true },
    { channel_number: 21, source_label: 'ST 3', stereo: true },
  ]);
});

test('the strip picker helpers: ranges, filters, shift-click and selection edits', async () => {
  const h = await import('../../src/utils/workspace');
  expect(h.parseNumberRanges('1-3, 8; 10–11 junk 5-4 0x')).toEqual([1, 2, 3, 4, 5, 8, 10, 11]);
  expect(h.parseNumberRanges('')).toEqual([]);
  expect(h.parseNumberRanges('1-99999', 10)).toHaveLength(11); // a typo cannot hang the page

  const items = [
    { id: 'a', kind: 'input', number: '1-2', label: 'Keys', group: 'keys' },
    { id: 'b', kind: 'input', number: '3', label: 'Kick', group: 'drums' },
    { id: 'c', kind: 'input', number: '4', label: 'Snare', group: 'drums' },
    { id: 'd', kind: 'fx', number: 'FX', label: 'Plate' },
    { id: 'e', kind: 'fxsend', number: 'FX send', label: 'Plate send' },
    { id: 'f', kind: 'mix', number: 'aux', label: 'Wedge 3' },
  ];
  expect(h.stripChannelNumbers(items[0])).toEqual([1, 2]);
  expect(h.stripChannelNumbers(items[3])).toEqual([]);
  // a range selects inputs by channel number (a ganged pair counts for both numbers), never FX/mixes
  expect(h.idsInRanges(items, '2-3')).toEqual(['a', 'b']);
  expect(h.idsInRanges(items, '3')).toEqual(['b']);
  expect(h.idsInRanges(items, 'nope')).toEqual([]);

  expect(h.filterStripItems(items, { query: 'plate' }).map((i) => i.id)).toEqual(['d', 'e']);
  expect(h.filterStripItems(items, { kinds: ['fx', 'fxsend'] }).map((i) => i.id)).toEqual(['d', 'e']);
  expect(h.filterStripItems(items, { group: 'drums' }).map((i) => i.id)).toEqual(['b', 'c']);
  expect(h.filterStripItems(items, { query: '3' }).map((i) => i.id)).toEqual(['b', 'f']); // number or label

  const order = items.map((i) => i.id);
  expect(h.rangeBetween(order, 'b', 'e')).toEqual(['b', 'c', 'd', 'e']);
  expect(h.rangeBetween(order, 'e', 'b')).toEqual(['b', 'c', 'd', 'e']);
  expect(h.rangeBetween(order, 'zz', 'b')).toEqual(['b']);

  expect(h.selectIds(['a'], ['a', 'b'])).toEqual(['a', 'b']);
  expect(h.deselectIds(['a', 'b', 'c'], ['b'])).toEqual(['a', 'c']);
  // invert only touches the visible rows
  expect(h.invertIds(['a', 'b'], ['b', 'c'])).toEqual(['a', 'c']);

  const sum = h.summariseSelection(items, ['a', 'b', 'c', 'd', 'e', 'f', 'gone'], 3);
  expect(sum.shown.map((i) => i.id)).toEqual(['a', 'b', 'c']);
  expect(sum.more).toBe(3);
  expect(sum.total).toBe(6);
});

test('soft patch by port: grouping, socket rows, paging and the expansion editor helpers', async () => {
  const h = await import('../../src/utils/workspace');
  const ports = [
    { device_id: 'D1', device_name: 'Desk', port_id: 'in-dante', direction: 'in', connector: 'dante', channels: 128 },
    { device_id: 'D1', device_name: 'Desk', port_id: 'out-dante', direction: 'out', connector: 'dante', channels: 64 },
    { device_id: 'D2', device_name: 'AR2412', port_id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 24 },
    { device_id: 'D2', device_name: 'AR2412', port_id: 'io', direction: 'both', connector: 'ethercon', channels: 1 },
  ];
  const inGroups = h.groupPortsByDevice(ports, 'in');
  expect(inGroups.map((g) => [g.device_name, g.ports.map((p) => p.port_id)])).toEqual([
    ['Desk', ['in-dante']],
    ['AR2412', ['in-xlr3', 'io']],
  ]);
  expect(h.groupPortsByDevice(ports, 'out').map((g) => g.ports.map((p) => p.port_id))).toEqual([['out-dante'], ['io']]);

  const sockets = Array.from({ length: 128 }, (_, i) => ({
    key: `D1:in-dante:${i + 1}`,
    device_id: 'D1',
    port_id: 'in-dante',
    socket: 128 - i, // deliberately unsorted
    dsp_source_channel_id: i === 127 ? 'c1' : undefined,
  }));
  const rows = h.portSockets(sockets, ports[0], 'dsp_source', new Map([['c1', 7]]));
  expect(rows).toHaveLength(128);
  expect(rows[0].socket).toBe(1);
  expect(rows[0]).toMatchObject({ owner: 'c1', ownerNumber: 7 }); // socket 1 is the unsorted last item
  expect(h.firstFreeSocket(rows)).toBe(2);
  expect(h.firstFreeSocket(rows, 100)).toBe(100);
  expect(h.pageOf(rows, 2, 64)[0].socket).toBe(65);
  expect(h.pageOf(rows, 2, 64)).toHaveLength(64);
  expect(h.portSockets(sockets, null, 'dsp_source')).toEqual([]);

  expect(h.expansionPayload([
    { protocol: ' Dante ', channels_in: '64', channels_out: 0 },
    { protocol: 'madi', channels_in: 0, channels_out: 0 }, // empty card dropped
    { protocol: '', channels_in: 4 },
  ])).toEqual([{ protocol: 'dante', channels_in: 64, channels_out: 0 }]);
  expect(h.expansionLimit({ max_channels: 64, max_channels_in: 32 }, 'in')).toBe(32);
  expect(h.expansionLimit({ max_channels: 64, max_channels_in: 32 }, 'out')).toBe(64);
  expect(h.expansionLimit({}, 'in')).toBeNull();
  const rowsForm = h.expansionFormRows([{ protocol: 'dante', slots: 1, max_channels: 64 }]);
  expect(rowsForm).toEqual([{ protocol: 'dante', slots: 1, max_channels: 64, max_channels_in: null, max_channels_out: null }]);
  expect(h.expansionFromForm([{ protocol: ' DSNAKE ', slots: '', max_channels: '48', max_channels_in: 24, max_channels_out: null }, { protocol: '' }])).toEqual([
    { protocol: 'dsnake', slots: null, max_channels: 48, max_channels_in: 24, max_channels_out: null },
  ]);
  // every strip kind has an icon, including FX sends (they were missing from the tray before)
  for (const kind of ['input', 'fx', 'mix', 'fxsend', 'dca', 'empty']) expect(h.stripKindIcon(kind)).not.toBe('help_outline');
  expect(h.stripKindIcon('nope')).toBe('help_outline');
});


test('shift-click selects the rows between the anchor and the clicked row over the visible rows only', async () => {
  const { toggleRowSelection, orderByNumber } = await import('../../src/utils/workspace');
  const visible = ['c2', 'c4', 'c6', 'c8']; // a filtered view: odd rows are hidden
  const first = toggleRowSelection([], { id: 'c2', visibleIds: visible });
  expect(first).toEqual({ selected: ['c2'], anchor: 'c2' });
  const range = toggleRowSelection(first.selected, { id: 'c6', shift: true, anchor: first.anchor, visibleIds: visible });
  expect(range.selected).toEqual(['c2', 'c4', 'c6']);
  // shift-clicking a selected row switches the whole span off
  const off = toggleRowSelection(range.selected, { id: 'c4', shift: true, anchor: 'c2', visibleIds: visible });
  expect(off.selected).toEqual(['c6']);
  // a stale anchor (filtered away) falls back to a plain toggle
  expect(toggleRowSelection(['c2'], { id: 'c8', shift: true, ctrl: true, anchor: 'gone', visibleIds: visible }).selected).toEqual(['c2', 'c8']);
  // a plain click switches to that row, replacing the selection; ctrl/cmd toggles it in and out
  expect(toggleRowSelection(['c2', 'c4'], { id: 'c6', visibleIds: visible }).selected).toEqual(['c6']);
  expect(toggleRowSelection(['c2'], { id: 'c6', ctrl: true, visibleIds: visible }).selected).toEqual(['c2', 'c6']);
  // the order auto patch uses is the channel order, whatever order the clicks came in
  const numbers = new Map([['a', 3], ['b', 1], ['c', 2]]);
  expect(orderByNumber(['a', 'b', 'c'], numbers)).toEqual(['b', 'c', 'a']);
});

test('range box, select-all and invert only touch the visible rows', async () => {
  const { idsInRanges, selectIds, deselectIds, invertIds, filterStripItems } = await import('../../src/utils/workspace');
  const items = Array.from({ length: 12 }, (_, i) => ({ id: `c${i + 1}`, kind: 'input', number: String(i + 1), label: i < 6 ? `Vox ${i + 1}` : `Gtr ${i + 1}` }));
  const visible = filterStripItems(items, { query: 'vox' });
  expect(visible).toHaveLength(6);
  const visibleIds = visible.map((i) => i.id);
  expect(idsInRanges(visible, '2-4, 11')).toEqual(['c2', 'c3', 'c4']); // 11 is hidden by the filter
  const all = selectIds(['c12'], visibleIds);
  expect(all).toEqual(['c12', ...visibleIds]);
  expect(invertIds(all, visibleIds)).toEqual(['c12']); // the hidden selection survives an invert
  expect(deselectIds(all, visibleIds)).toEqual(['c12']);
});

test('the built-in FX helpers', async () => {
  const { fxIsConfigured, fxConfiguredCount, fxResetEngine } = await import('../../src/utils/workspace');
  const placeholder = { id: 'fx1', name: 'FX 1', type: 'other', sends: [] };
  expect(fxIsConfigured(placeholder)).toBe(false);
  expect(fxIsConfigured({ ...placeholder, name: 'Plate' })).toBe(true);
  expect(fxIsConfigured({ ...placeholder, type: 'reverb' })).toBe(true);
  expect(fxIsConfigured({ ...placeholder, sends: ['c1'] })).toBe(true);
  expect(fxConfiguredCount([placeholder, { ...placeholder, id: 'fx2', type: 'delay' }])).toBe(1);
  const reset = fxResetEngine({ id: 'fx2', name: 'Plate', type: 'reverb', sends: ['c1'], stereo_return: false, send_mode: 'stereo' }, 2);
  expect(reset).toEqual({ id: 'fx2', name: 'FX 2', type: 'other', stereo_return: true, send_mode: 'mono', sends: [] });
  expect(fxIsConfigured(reset)).toBe(false);
});

test('auto patch bodies and bulk clears for inputs, direct outs and bus outputs', async () => {
  const { autoPatchBody, bulkClearBody, fieldOfMode, softFieldInfo } = await import('../../src/utils/workspace');
  expect(['in', 'out', 'bus'].map(fieldOfMode)).toEqual(['dsp_source', 'direct_out', 'out_socket']);
  expect(softFieldInfo('out_socket').idsKey).toBe('bus_ids');
  expect(softFieldInfo('direct_out').direction).toBe('out');
  const port = { device_id: 'd1', port_id: 'out-xlr3' };
  expect(autoPatchBody('direct_out', ['c1', 'c2'], port, { start: 5, skip: false, dry: true })).toEqual({
    field: 'direct_out',
    channel_ids: ['c1', 'c2'],
    device_id: 'd1',
    port_id: 'out-xlr3',
    start_socket: 5,
    skip_taken: false,
    dry_run: true,
  });
  const bus = autoPatchBody('out_socket', ['b1'], port, { start: 0 });
  expect(bus.bus_ids).toEqual(['b1']);
  expect('channel_ids' in bus).toBe(false);
  expect(bus.start_socket).toBe(1); // never below 1
  expect(bulkClearBody('out_socket', ['b1', 'b2'])).toEqual({
    field: 'out_socket',
    assignments: [{ bus_id: 'b1', ref: null }, { bus_id: 'b2', ref: null }],
  });
  expect(bulkClearBody('dsp_source', ['c1']).assignments[0]).toEqual({ channel_id: 'c1', ref: null });
});

test('output sockets show whether a direct out or a bus holds them', async () => {
  const { portSocketsOut, groupPortsByDevice } = await import('../../src/utils/workspace');
  const sockets = [
    { device_id: 'd1', port_id: 'out-xlr3', socket: 2, direct_out_channel_id: 'c1' },
    { device_id: 'd1', port_id: 'out-xlr3', socket: 1, out_socket_bus_id: 'b1' },
    { device_id: 'd1', port_id: 'out-xlr3', socket: 3 },
    { device_id: 'd2', port_id: 'out-xlr3', socket: 1 },
  ];
  const rows = portSocketsOut(sockets, { device_id: 'd1', port_id: 'out-xlr3' }, new Map([['c1', 7]]), new Map([['b1', 2]]));
  expect(rows.map((r) => [r.socket, r.ownerKind, r.ownerLabel])).toEqual([
    [1, 'bus', 'Mix 2'],
    [2, 'channel', 'Ch 7'],
    [3, null, ''],
  ]);
  expect(portSocketsOut(sockets, null, new Map(), new Map())).toEqual([]);
  // the port list for outputs includes 'both' ports and skips input-only ones
  const ports = [
    { device_id: 'd1', device_name: 'Box', port_id: 'in-xlr3', direction: 'in' },
    { device_id: 'd1', device_name: 'Box', port_id: 'out-xlr3', direction: 'out' },
    { device_id: 'd2', device_name: 'Card', port_id: 'dante', direction: 'both' },
  ];
  expect(groupPortsByDevice(ports, 'out').flatMap((g) => g.ports.map((p) => p.port_id))).toEqual(['out-xlr3', 'dante']);
});

// --- soft patch in the signal flow and the chain editor --------------------------------------

const softChannel = {
  id: 'ch1',
  kind: 'channel',
  name: 'Vox',
  attributes: {
    channel_number: 5,
    list_id: 'L',
    dsp_source: { device_id: 'box', port_id: 'in-xlr3', socket: 5 },
  },
};
const softDevices = [
  { id: 'box', name: 'AR2412', kind: 'analog_stagebox', ports: [{ id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 24 }] },
  { id: 'snake', name: 'Snake', kind: 'analog_snake', ports: [] },
  { id: 'desk', name: 'GLD', kind: 'mixer', device_type: 'mixer', sound_list_id: 'L', ports: [] },
];

test('the soft patch is described for the flow', async () => {
  const { softPatchInfo } = await import('../../src/utils/workspace');
  expect(softPatchInfo(softChannel, softDevices)).toMatchObject({ socket: 5, connector: 'XLR3', label: 'In 5 (XLR3)', device_name: 'AR2412', port_id: 'in-xlr3' });
  expect(softPatchInfo({ attributes: {} }, softDevices)).toBeNull();
});

test('every hop in the signal flow names its exact sockets on both ends (#263)', async () => {
  const { channelFlowTree, flowTree } = await import('../../src/utils/workspace');
  const devices = [
    ...softDevices.filter((d) => d.id !== 'snake'),
    { id: 'snake', name: 'Snake', kind: 'analog_snake', ports: [
      { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 16 },
      { id: 'out-xlr3', direction: 'out', connector: 'xlr3', channels: 16 },
    ] },
    { id: 'mic', name: 'SM58', kind: 'mic', ports: [{ id: 'out-xlr3', direction: 'out', connector: 'xlr3' }] },
  ];
  const channel = { ...softChannel, attributes: { ...softChannel.attributes, source_device_id: 'mic' } };
  const edges = [
    { id: 'e-src', signal: 'audio', src_device_id: 'mic', dst_device_id: 'snake', src_port: 'out-xlr3', dst_port: 'in-xlr3',
      attributes: { channel_source: true, channel_id: 'ch1', dst_socket: 7 } },
    { id: 'e0', signal: 'audio', src_device_id: 'snake', dst_device_id: 'box', src_port: 'out-xlr3', dst_port: 'in-xlr3',
      attributes: { chain: 'ch1', position: 0, src_socket: 2, dst_socket: 5 } },
    { id: 'e1', signal: 'audio', src_device_id: 'box', dst_device_id: 'ch1', src_port: 'out', dst_port: 'in',
      attributes: { chain: 'ch1', position: 1 } },
  ];
  const steps = [
    { device_id: 'snake', in_port: 'in-xlr3', in_socket: 7, out_port: 'out-xlr3', out_socket: 2 },
    { device_id: 'box', in_port: 'in-xlr3', in_socket: 5, patch_label: 'In 5' },
  ];
  const [root] = channelFlowTree(channel, edges, devices, 'Vox', steps);
  expect(root.label).toBe('SM58');
  const snake = root.children[0];
  expect([snake.label, snake.in_port, snake.out_port]).toEqual(['Snake', 'XLR3 in 7', 'XLR3 out 2']);
  expect([snake.children[0].label, snake.children[0].in_port]).toEqual(['AR2412', 'XLR3 in 5']);
  // without edges yet (a save the graph has not caught up with), the step's own sockets are shown
  const [early] = channelFlowTree(channel, [], devices, 'Vox', steps);
  const earlySnake = early.children[0];
  expect([earlySnake.in_port, earlySnake.out_port]).toEqual(['XLR3 in 7', 'XLR3 out 2']);
  // the plain flow (buses, video) reads them too; an older free-text port is printed as typed
  const [plain] = flowTree('Mix 1', [
    { device_id: 'snake', out_port: 'out-xlr3', out_socket: 4 },
    { device_id: 'box', in_port: 'XLR 9 (old text)' },
  ], devices);
  expect(plain.children[0].out_port).toBe('XLR3 out 4');
  expect(plain.children[0].children[0].in_port).toBe('XLR 9 (old text)');
  // video steps carry the cable into them: `source_*` is the parent's output, `input_*` the step's
  // own input, so the parent box shows the out and the child box the in (section 8)
  const [video] = flowTree('', [
    { device_id: 'snake', source_port: '', input_port: 'in-xlr3', input_socket: 1 },
    { device_id: 'box', source_port: 'out-xlr3', source_socket: 3, input_port: 'in-xlr3', input_socket: 2 },
  ], devices);
  expect([video.label, video.in_port, video.out_port]).toEqual(['Snake', 'XLR3 in 1', 'XLR3 out 3']);
  expect([video.children[0].label, video.children[0].in_port, video.children[0].out_port]).toEqual(['AR2412', 'XLR3 in 2', '']);
});

test('every cable in the signal flow names both of its ends, and a console transport names none', async () => {
  const { channelFlowTree, flowTree, busFlowTree, cableEnds, singleOut } = await import('../../src/utils/workspace');
  const devices = [
    ...softDevices.filter((d) => d.id !== 'snake'),
    { id: 'snake', name: 'Snake', kind: 'analog_snake', ports: [
      { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 16 },
      { id: 'out-xlr3', direction: 'out', connector: 'xlr3', channels: 16 },
    ] },
    { id: 'mic', name: 'SM58', kind: 'mic', ports: [{ id: 'out-xlr3', direction: 'out', connector: 'xlr3' }] },
  ];
  const channel = { ...softChannel, attributes: { ...softChannel.attributes, source_device_id: 'mic' } };
  const steps = [
    { device_id: 'snake', in_port: 'in-xlr3', in_socket: 7, out_port: 'out-xlr3', out_socket: 2 },
    { device_id: 'box', in_port: 'in-xlr3', in_socket: 5, patch_label: 'In 5' },
  ];
  const [mic] = channelFlowTree(channel, [], devices, 'Vox', steps);
  const snake = mic.children[0];
  const box = snake.children[0];
  const strip = box.children[0];
  // mic -> Snake In 7, Snake Out 2 -> AR2412 In 5 (soft patch), then the dSnake to the strip
  expect(cableEnds(snake.from_port, snake)).toBe('? → In 7');
  expect(cableEnds(box.from_port, box)).toBe('Out 2 → In 5');
  expect(strip.transport).toBe(true);

  // a box with several outputs: each child's cable names the output it really leaves by
  const branches = flowTree('Mix 1', [
    { device_id: 'snake', out_port: 'out-xlr3', out_socket: 4 },
    { device_id: 'box', in_port: 'in-xlr3', in_socket: 9, parent_index: 0 },
  ], devices);
  expect(cableEnds(branches[0].children[0].children[0].from_port, branches[0].children[0].children[0])).toBe('Out 4 → In 9');

  // a bus leaving AR2412 by Out 9 and Out 11: one box (no cable from the bus to it), and the
  // speaker patched from the Out 11 hop says so even though the hops were merged into one box
  const bus = {
    id: 'main',
    name: 'Main',
    out_endpoints: [
      { refs: [{ device_id: 'snake', port_id: 'out-xlr3', socket: 9 }] },
      { refs: [{ device_id: 'snake', port_id: 'out-xlr3', socket: 11 }] },
    ],
  };
  const tree = busFlowTree(bus, [
    { device_id: 'snake', out_port: 'out-xlr3', out_socket: 9, parent_index: null },
    { device_id: 'snake', out_port: 'out-xlr3', out_socket: 11, parent_index: null },
    { device_id: 'box', in_port: 'in-xlr3', in_socket: 3, parent_index: 1 },
  ], devices, []);
  const out = tree[0].children[0];
  expect(out.transport).toBe(true);
  expect(out.out_port).toBe('Out 9, Out 11');
  expect(cableEnds(out.children[0].from_port ?? singleOut(out.out_port), out.children[0])).toBe('Out 11 → In 3');
  // a list of outputs is never guessed as one cable's end
  expect(singleOut('Out 9, Out 11')).toBe('');
  expect(cableEnds('', { in_port: '' })).toBe('');
  expect(cableEnds('XLR3 out', { in_port: 'XLR3 in 2' })).toBe('XLR3 out → In 2');
});

test('a stereo hop feeds R from its second socket, and a stale socket label is not printed under the ends', async () => {
  const { busFlowTree, cableEnds, cableNote } = await import('../../src/utils/workspace');
  const devices = [
    { id: 'box', name: 'AR2412', ports: [{ id: 'out-xlr3', direction: 'out', connector: 'xlr3', channels: 24 }] },
    { id: 'spk', name: 'DXR10', ports: [{ id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 2 }] },
  ];
  const pair = (a: number) => ({ refs: [a, a + 1].map((socket) => ({ device_id: 'box', port_id: 'out-xlr3', socket })) });
  const bus = { id: 'k', name: 'Kyrksal', mode: 'stereo', out_endpoints: [pair(11), pair(9)] };
  const steps = (side: string) => [
    { device_id: 'box', out_port: 'out-xlr3', out_socket: 11, parent_index: null },
    { device_id: 'box', out_port: 'out-xlr3', out_socket: 9, parent_index: null },
    { device_id: 'spk', in_port: 'in-xlr3', in_socket: 1, parent_index: 1, bus_connector: side, patch_label: 'In 2', connector: 'xlr3' },
  ];
  const spkOf = (side: string) => busFlowTree(bus, steps(side), devices, [])[0].children[0].children[0];
  expect(cableEnds(spkOf('L').from_port, spkOf('L'))).toBe('Out 9 → In 1');
  expect(cableEnds(spkOf('R').from_port, spkOf('R'))).toBe('Out 10 → In 1');
  // under the arrow: the connector, not the old generated "In 2" that contradicts "In 1"
  expect(cableNote(spkOf('L'), true)).toBe('xlr3');
  expect(cableNote({ patch_label: 'Kick split', connector: 'xlr3' }, true)).toBe('Kick split · xlr3');
  expect(cableNote({ patch_label: 'Out 9-10, Out 11-12' }, true)).toBe('');
  // with no ends to show, the label is all there is, so it stays
  expect(cableNote({ patch_label: 'In 2', connector: 'xlr3' }, false)).toBe('In 2 · xlr3');
});

test('a video output flow starts at the switcher and ends at its destination (section 8)', async () => {
  const { flowTree } = await import('../../src/utils/workspace');
  const devices = [
    { id: 'atem', name: 'ATEM', ports: [{ id: 'out-sdi', direction: 'out', connector: 'sdi', channels: 4 }] },
    { id: 'conv', name: 'Converter', ports: [{ id: 'in-sdi', direction: 'in', connector: 'sdi' }] },
    { id: 'rec', name: 'HyperDeck', ports: [{ id: 'in-sdi', direction: 'in', connector: 'sdi' }] },
  ];
  // ATEM -> Converter and ATEM -> HyperDeck: two branches, each ending at the output row
  const roots = flowTree(null, [
    { device_id: 'atem', source_port: '', input_port: '', parent_index: null },
    { device_id: 'conv', source_port: 'out-sdi', source_socket: 2, input_port: 'in-sdi', parent_index: 0 },
    { device_id: 'rec', source_port: 'out-sdi', source_socket: 3, input_port: 'in-sdi', parent_index: 0 },
  ], devices, { separateRoots: true, sinkLabel: 'Front LED wall' });
  expect(roots.map((r) => r.label)).toEqual(['ATEM']);
  expect(roots[0].out_port).toBe('SDI out 2, SDI out 3');
  expect(roots[0].children.map((c) => [c.label, c.children[0]?.label, c.children[0]?.kind])).toEqual([
    ['Converter', 'Front LED wall', 'destination'],
    ['HyperDeck', 'Front LED wall', 'destination'],
  ]);
});

test('the auto patch preview reads in signal order (section 8)', async () => {
  const w = await import('../../src/utils/workspace');
  expect(w.planRowText({ channel_number: 5, socket: 12 }, 'Ch', { input: true })).toBe('In 12 → Ch 5');
  expect(w.planRowText({ channel_number: 5, socket: 12 }, 'Ch')).toBe('Ch 5 → Out 12');
  expect(w.planRowText({ channel_number: 2, name: 'IEM', sockets: [3, 4] }, 'Mix', { outWord: 'Ut' })).toBe('Mix 2 IEM → Ut 3–4');
});

test('the signal flow keeps the soft-patched stagebox even when the chain hop edge is missing', async () => {
  const { channelFlowTree } = await import('../../src/utils/workspace');
  // Production case: dsp_source says the channel is patched to the AR2412, but the chain graph has
  // no hop for it (stale/missing edge). The flow adds the hop for display instead
  // of showing the source wired straight into the mixer strip.
  const sourceEdge = { id: 'e0', signal: 'audio', src_device_id: 'pro-d2', dst_device_id: 'ch1', src_port: 'out', dst_port: 'in',
    attributes: { channel_source: true, channel_id: 'ch1' } };
  const devices = [...softDevices, { id: 'pro-d2', name: 'Pro D2', kind: 'other', ports: [] }];
  const [root] = channelFlowTree(softChannel, [sourceEdge], devices, 'Drums', []);
  const stagebox = root.children.find((n) => n.label === 'AR2412');
  expect(stagebox).toBeDefined();
  expect(stagebox.soft_patch).toEqual({ connector: 'XLR3', socket: 5 });
  expect(stagebox.children[0]).toMatchObject({ kind: 'channel', label: 'GLD · Ch 5 Drums' });
});

test('the signal flow of a soft-patched channel shows the socket and ends on the console strip', async () => {
  const { channelFlowTree } = await import('../../src/utils/workspace');
  const edges = [
    { id: 'e0', signal: 'audio', src_device_id: 'snake', dst_device_id: 'box', src_port: 'out', dst_port: 'in-xlr3',
      attributes: { chain: 'ch1', position: 0, dst_socket: 5, connector: 'xlr3', patch_label: 'Out 2' } },
    { id: 'e1', signal: 'audio', src_device_id: 'box', dst_device_id: 'ch1', src_port: 'out', dst_port: 'in',
      attributes: { chain: 'ch1', position: 1, connector: 'xlr3', patch_label: 'In 5' } },
  ];
  const steps = [
    { device_id: 'snake', connector: '', patch_label: 'Out 2', in_port: '', out_port: '' },
    { device_id: 'box', connector: 'xlr3', patch_label: 'In 5', in_port: '', out_port: '' },
  ];
  const [root] = channelFlowTree(softChannel, edges, softDevices, 'Vox', steps);
  // route: snake -> box (soft patch) -> channel strip, source side first
  expect(root.label).toBe('Snake');
  const box = root.children[0];
  expect(box.label).toBe('AR2412');
  expect(box.soft_patch).toEqual({ connector: 'XLR3', socket: 5 });
  const strip = box.children[0];
  expect(strip.kind).toBe('channel');
  expect(strip.label).toBe('GLD · Ch 5 Vox');
  // the link from the soft-patched box to the strip is the console's own transport (a dSnake):
  // "In 5" and the XLR belong to the cable into the box and its "XLR3 in 5", not to this link
  expect(strip.connector).toBe('');
  expect(strip.patch_label).toBe('');
});

// --- bus endpoints, split sources, history names, grid picker, review fixes -----------------------------

test('a stereo bus needs two adjacent sockets and endpoints read as "AR2412 · Out 3–4"', async () => {
  const w = await import('../../src/utils/workspace');
  expect([w.busWidth('mono'), w.busWidth('stereo'), w.busWidth('lcr'), w.busWidth('odd')]).toEqual([1, 2, 3, 1]);
  expect(w.socketRunText([3, 4])).toBe('3–4');
  expect(w.socketRunText([3, 7])).toBe('3 / 7');
  expect(w.socketRunText([5])).toBe('5');
  const names = new Map([['box', 'AR2412']]);
  const stereo = { id: 'e1', refs: [{ device_id: 'box', port_id: 'out-xlr3', socket: 3 }, { device_id: 'box', port_id: 'out-xlr3', socket: 4 }] };
  expect(w.endpointLabel(stereo, names)).toBe('AR2412 · Out 3–4');
  expect(w.endpointLabel(stereo, names, { out: 'Ut' })).toBe('AR2412 · Ut 3–4');
  expect(w.endpointSides(stereo, 'stereo')).toBe('L 3, R 4');
  expect(w.endpointSides({ refs: [{ socket: 9 }] }, 'mono')).toBe('9');
  // a mono endpoint on a bus switched to stereo is short one socket
  const bus = { mode: 'stereo', out_endpoints: [{ id: 'e', refs: [{ socket: 3 }] }, stereo] };
  expect(w.endpointShortages(bus)).toEqual([{ endpoint: bus.out_endpoints[0], have: 1, need: 2 }]);
  expect(w.endpointShortages({ mode: 'mono', out_endpoints: [{ refs: [{ socket: 1 }] }] })).toEqual([]);
});

test('a tap claims a run of free adjacent sockets, or says it does not fit', async () => {
  const w = await import('../../src/utils/workspace');
  const rows = [1, 2, 3, 4].map((socket) => ({ socket, owner: socket === 3 ? 'other' : null }));
  expect(w.busRunAt(rows, 1, 2)?.map((r) => r.socket)).toEqual([1, 2]);
  expect(w.busRunAt(rows, 2, 2)).toBeNull(); // 3 is taken
  expect(w.busRunAt(rows, 4, 2)).toBeNull(); // runs off the port
  expect(w.busRunAt(rows, 3, 1, 'other')?.length).toBe(1); // a bus's own socket counts as free
  expect(w.planRowText({ channel_number: 2, name: 'IEM', sockets: [3, 4], socket: 3 }, 'Mix')).toBe('Mix 2 IEM → Out 3–4');
});

test('auto patch bodies carry append for buses and allow_shared for inputs only', async () => {
  const { autoPatchBody } = await import('../../src/utils/workspace');
  const port = { device_id: 'd', port_id: 'out-xlr3' };
  expect(autoPatchBody('out_socket', ['b'], port, { append: true, shared: true })).toMatchObject({ field: 'out_socket', bus_ids: ['b'], append: true });
  expect(autoPatchBody('out_socket', ['b'], port, { append: true, shared: true })).not.toHaveProperty('allow_shared');
  expect(autoPatchBody('dsp_source', ['c'], { device_id: 'd', port_id: 'in' }, { shared: true })).toMatchObject({ allow_shared: true });
  expect(autoPatchBody('dsp_source', ['c'], port, {})).not.toHaveProperty('allow_shared');
  expect(autoPatchBody('direct_out', ['c'], port, { append: true })).not.toHaveProperty('append');
});

test('a split source shows every owner of the socket and builds the hint names', async () => {
  const { portSockets, sharedChannelsText, numberedLabel } = await import('../../src/utils/workspace');
  const rows = portSockets(
    [
      { device_id: 'd', port_id: 'in', socket: 1, dsp_source_channel_ids: ['a', 'b'], dsp_source_channel_id: 'a' },
      { device_id: 'd', port_id: 'in', socket: 2, dsp_source_channel_ids: ['a'], dsp_source_channel_id: 'a' },
      { device_id: 'd', port_id: 'in', socket: 3 },
    ],
    { device_id: 'd', port_id: 'in' },
    'dsp_source',
    new Map([['a', 1], ['b', 7]]),
  );
  expect(rows.map((r) => [r.shared, r.owners.length])).toEqual([[true, 2], [false, 1], [false, 0]]);
  expect(rows[0].ownerLabel).toBe('Ch 1');
  // a native stereo strip holds L and R: each of its two sockets says which side it is
  const stereo = portSockets(
    [
      { device_id: 'd', port_id: 'in', socket: 7, dsp_source_channel_id: 'k', dsp_source_side: 'L' },
      { device_id: 'd', port_id: 'in', socket: 8, dsp_source_channel_id: 'k', dsp_source_side: 'R' },
    ],
    { device_id: 'd', port_id: 'in' },
    'dsp_source',
    new Map([['k', 5]]),
    new Map([['k', 'Keys']]),
  );
  expect(stereo.map((r) => r.ownerName)).toEqual(['Keys L', 'Keys R']);
  expect(sharedChannelsText([{ channel_number: 3 }, { channel_number: 4 }])).toBe('Ch 3, Ch 4');
  expect(sharedChannelsText([])).toBe('');
  // "Ch 1 L" must not become "Ch 1 Ch 1 L"
  expect(numberedLabel('Ch', 1, 'Ch 1 L')).toBe('Ch 1 L');
  expect(numberedLabel('Ch', 1, 'Ch1')).toBe('Ch1');
  expect(numberedLabel('Ch', 12, 'Ch 1 L')).toBe('Ch 12 Ch 1 L');
  expect(numberedLabel('Ch', 3, 'Kick')).toBe('Ch 3 Kick');
  expect(numberedLabel('Mix', 2, '')).toBe('Mix 2');
});

test('history step names are translated by action, then verb + noun, then the English label', async () => {
  const { historyStepLabel } = await import('../../src/utils/workspace');
  const dict: Record<string, string> = {
    'history.actions.update_channel': 'Ändra kanal',
    'history.verbs.create': 'Skapa',
    'history.verbs.delete': 'Ta bort',
    'history.nouns.fixture': 'armatur',
  };
  const tr = { has: (k: string) => k in dict, t: (k: string) => dict[k] };
  expect(historyStepLabel({ action: 'update_channel', label: 'Update channel' }, tr)).toBe('Ändra kanal');
  expect(historyStepLabel({ action: 'create_fixture', label: 'Create fixture' }, tr)).toBe('Skapa armatur');
  // a noun without a translation falls back to the server's label, never a half-translated string
  expect(historyStepLabel({ action: 'create_mystery', label: 'Create mystery' }, tr)).toBe('Create mystery');
  expect(historyStepLabel({ action: 'frobnicate_x', label: 'Frobnicate x' }, tr)).toBe('Frobnicate x');
  expect(historyStepLabel({ action: '', label: 'Anything' }, tr)).toBe('Anything');
  expect(historyStepLabel({ action: 'odd_thing' }, tr)).toBe('odd thing');
});

test('every history action the Swedish and English dictionaries name has both translations', async () => {
  // the transpiler may wrap the ES default export once more
  const unwrap = (m: { default: any }) => (m.default?.history ? m.default : m.default?.default);
  const en = unwrap(await import('../../src/i18n/locales/en.js'));
  const sv = unwrap(await import('../../src/i18n/locales/sv.js'));
  for (const part of ['actions', 'verbs', 'nouns'] as const) {
    expect(Object.keys(sv.history[part]).sort()).toEqual(Object.keys(en.history[part]).sort());
  }
  for (const key of ['set_dcas', 'set_fx', 'bulk_soft_patch', 'auto_soft_patch', 'set_bus_socket', 'add_to_faders', 'set_fader_layout', 'replace_channel_chain', 'set_console_profile', 'link_channels']) {
    expect(sv.history.actions[key], key).toBeTruthy();
    expect(sv.history.actions[key]).not.toBe(en.history.actions[key]);
  }
});

test('the picker grid pages long lists and a shift-tap selects the run between two tiles', async () => {
  const { pageOf, toggleRowSelection } = await import('../../src/utils/workspace');
  const ids = Array.from({ length: 250 }, (_, i) => `s${i + 1}`);
  expect(pageOf(ids, 1, 120)).toHaveLength(120);
  expect(pageOf(ids, 3, 120)).toHaveLength(10);
  let state = toggleRowSelection([], { id: 's2', visibleIds: ids });
  state = toggleRowSelection(state.selected, { id: 's5', shift: true, anchor: state.anchor, visibleIds: ids });
  expect(state.selected).toEqual(['s2', 's3', 's4', 's5']);
  // tapping a selected tile again turns it off
  expect(toggleRowSelection(state.selected, { id: 's3', ctrl: true, visibleIds: ids }).selected).not.toContain('s3');
});

test('the mixer proposal response becomes the need line and one suggestion per candidate', async () => {
  const { proposalFromResponse } = await import('../../src/utils/workspace');
  const out = proposalFromResponse({ need: { strips: 24, mixes: 6 }, candidates: [{ product_id: '7', name: 'GLD-80', fits: true }] });
  expect(out.need).toEqual({ strips: 24, mixes: 6 });
  expect(out.suggestions).toEqual([{ product_id: '7', name: 'GLD-80', fits: true, id: '7' }]);
  expect(proposalFromResponse(undefined)).toEqual({ need: null, suggestions: [] });
});

test('the flow starts at the typed source and never at the console link', async () => {
  const { channelFlowTree } = await import('../../src/utils/workspace');
  const gld = { id: 'gld', name: 'GLD-80', kind: 'mixer', sound_list_id: 'list', ports: [{ id: 'out-ethernet', direction: 'out', connector: 'ethernet' }] };
  const box = {
    id: 'box',
    name: 'AR2412',
    kind: 'analog_stagebox',
    ports: [
      { id: 'in-xlr3', direction: 'in', connector: 'xlr3', channels: 24 },
      { id: 'in-ethernet', direction: 'in', connector: 'ethernet' },
    ],
  };
  const channel = { id: 'ch1', kind: 'channel', name: 'Ch 1', attributes: { list_id: 'list', channel_number: 1, device: 'SM58' } };
  const edges = [
    // the console's own link into the stagebox: not where the signal comes from
    { id: 'link', signal: 'audio', src_device_id: 'gld', src_port: 'out-ethernet', dst_device_id: 'box', dst_port: 'in-ethernet', attributes: {} },
    { id: 'hop', signal: 'audio', src_device_id: 'box', src_port: 'out', dst_device_id: 'ch1', dst_port: 'in', attributes: { chain: 'ch1', position: 0 } },
  ];
  const tree = channelFlowTree(channel, edges, [gld, box, channel], 'Ch 1', [{ device_id: 'box', connector: 'xlr3', patch_label: 'In 1' }]);
  expect(tree[0].kind).toBe('source');
  expect(tree[0].label).toBe('SM58');
  expect(JSON.stringify(tree)).not.toContain('out-ethernet');
  // no typed source and no linked gear: the console link is still not invented as a source
  const bare = { ...channel, attributes: { list_id: 'list', channel_number: 1 } };
  const without = channelFlowTree(bare, edges, [gld, box, bare], 'Ch 1', [{ device_id: 'box', connector: 'xlr3', patch_label: 'In 1' }]);
  expect(without[0].kind).not.toBe('source');
});


test('a name typed into Edit patch becomes a pass-through device guessed from the name', () => {
  const snake = guessChainDevice('Snake 16');
  expect(snake.device_type).toBe('analog_stagebox');
  expect(snake.count).toBe(16);
  expect(snake.passive).toBe(true);
  expect(snake.ports).toEqual([
    { direction: 'in', connector: 'xlr3', count: 16 },
    { direction: 'out', connector: 'xlr3', count: 16 },
  ]);
  expect(guessChainDevice('Splitter').device_type).toBe('split');
  expect(guessChainDevice('Patch panel 24').device_type).toBe('patchbay');
  expect(guessChainDevice('Patch panel 24').count).toBe(24);
  expect(guessChainDevice('Dante stagebox 32').device_type).toBe('digital_stagebox');
  expect(guessChainDevice('Dante stagebox 32').passive).toBe(false);
  // a model number is not a channel count; an unknown name is a plain 1-in 1-out device
  const model = guessChainDevice('AR2412');
  expect(model.device_type).toBe('other');
  expect(model.count).toBe(1);
  expect(guessChainDevice('').ports).toHaveLength(2);
});

test('the typed chain device is created with exactly the typed name, both directions, no mains for a snake', () => {
  const body = newChainDeviceBody('  Snake 8 ');
  expect(body.name).toBe('Snake 8');
  expect(body.device_type).toBe('analog_stagebox');
  expect(body.power_inlet).toBe('none');
  expect(body.ports.map((p: { direction: string }) => p.direction).sort()).toEqual(['in', 'out']);
  expect(body.ports.every((p: { count: number }) => p.count === 8)).toBe(true);
  expect(newChainDeviceBody('Dante stagebox').power_inlet).not.toBe('none');
});

test('typing in the step picker offers Create unless a device with that exact name exists', () => {
  const options = [
    { label: 'AR2412', value: 'd1' },
    { label: 'Snake 16', value: 'd2' },
  ];
  const label = (text: string) => `Create "${text}"`;
  const fresh = chainDeviceOptions(options, 'Snake 8', label);
  expect(fresh[0]).toEqual({ label: 'Create "Snake 8"', value: 'new:Snake 8', create: true });
  expect(fresh.slice(1)).toEqual([]); // 'snake 8' matches no existing label
  // a partial match lists the match after the create option
  expect(chainDeviceOptions(options, 'snake', label).map((o: { value: string }) => o.value)).toEqual(['new:snake', 'd2']);
  // the exact name (any case) offers only that device: no duplicate
  expect(chainDeviceOptions(options, ' snake 16 ', label)).toEqual([options[1]]);
  // nothing typed lists everything
  expect(chainDeviceOptions(options, '', label)).toEqual(options);
  expect(findDeviceByName([{ id: 'd1', name: 'AR2412' }], ' ar2412 ')?.id).toBe('d1');
  expect(findDeviceByName([{ id: 'd1', name: 'AR2412' }], 'AR')).toBeNull();
  expect(isNewDeviceValue(newDeviceValue('X'))).toBe(true);
  expect(newDeviceName('new: Foo ')).toBe('Foo');
  expect(newDeviceName('uuid-1')).toBe('');
});


test('pair captions and short names fit a tile', async () => {
  const { pairCaption, shortDeviceName } = await import('../../src/utils/workspace');
  expect(pairCaption('Drums L', 'Drums R')).toBe('Drums L/R');
  expect(pairCaption('Kick', 'Snare')).toBe('Kick · Snare');
  expect(pairCaption('Kick', '')).toBe('Kick');
  expect(pairCaption('', '')).toBe('');
  // an unsuffixed shared name is not collapsed: two channels that merely have the same name
  expect(pairCaption('Keys', 'Keys')).toBe('Keys L/R');
  expect(shortDeviceName('AR2412')).toBe('AR2412');
  expect(shortDeviceName('Allen & Heath AR2412')).toBe('Allen');
  expect(shortDeviceName('Digital stagebox rack')).toBe('Digital');
  expect(shortDeviceName('ABCDEFGHIJKLMNOP')).toBe('ABCDEFGH…');
  expect(shortDeviceName('')).toBe('?');
});

test('soft patch tiles show number, name, routing, pairing and split badge; pairs are bridged', async () => {
  const { softPatchTiles, routingShort, busRoutingShort, softTileTitle } = await import('../../src/utils/workspace');
  const names = new Map([['box', 'AR2412'], ['dante', 'Allen & Heath Dante card']]);
  const ref = (device, port, socket) => ({ device_id: device, port_id: port, socket });
  const strips = [
    { id: 'c1', channel_number: 1, source_label: 'Keys L', dsp_source: ref('box', 'in-xlr3', 5), is_stereo_linked: true, stereo_link_role: 'primary', stereo_partner_id: 'c2', shared_with: [{ channel_id: 'c9', channel_number: 9 }] },
    { id: 'c2', channel_number: 2, source_label: 'Keys R', dsp_source: ref('dante', 'in-dante', 12), is_stereo_linked: true, stereo_link_role: 'secondary', stereo_partner_id: 'c1', shared_with: [] },
    { id: 'c3', channel_number: 3, source_label: '', dsp_source: null, direct_out: ref('box', 'out-xlr3', 2), dsp_source_orphaned: false },
    { id: 'c4', channel_number: 4, source_label: 'Gone', dsp_source: ref('ghost', 'in-x', 1), dsp_source_orphaned: true },
  ];
  const tiles = softPatchTiles(strips, { mode: 'in', deviceNames: names });
  expect(tiles.map((t) => [t.number, t.name, t.routing, t.patched, t.pair, t.bridge, t.shared])).toEqual([
    [1, 'Keys L', 'AR2412 · 5', true, 'L', 'start', 2],
    [2, 'Keys R', 'Allen · 12', true, 'R', 'end', 0],
    [3, '', '—', false, null, null, 0],
    [4, 'Gone', '? · 1', true, null, null, 0],
  ]);
  expect(tiles[3].orphaned).toBe(true); // a socket whose device is gone is flagged
  expect(tiles[1].routingTitle).toBe('Allen & Heath Dante card · in-dante #12');
  expect(softTileTitle(tiles[0])).toBe('Ch 1 Keys L · AR2412 · in-xlr3 #5 · L (stereo)');
  // direct-out mode reads the other field and has no split badge
  const outs = softPatchTiles(strips, { mode: 'out', deviceNames: names });
  expect(outs[2].routing).toBe('AR2412 · 2');
  expect(outs[3].orphaned).toBe(false); // the orphan flag follows the field of the mode
  expect(outs.every((t) => t.shared === 0)).toBe(true);
  // a pair is bridged only when its legs are neighbours in the shown order
  const apart = softPatchTiles([strips[0], strips[2], strips[1]], { mode: 'in', deviceNames: names });
  expect(apart.map((t) => t.bridge)).toEqual([null, null, null]);
  expect(routingShort(null, names).text).toBe('—');
});

test('bus tiles show the first endpoint, extra endpoints and a mismatch', async () => {
  const { softPatchTiles, busRoutingShort } = await import('../../src/utils/workspace');
  const names = new Map([['box', 'AR2412']]);
  const ep = (...sockets) => ({ id: `e${sockets[0]}`, refs: sockets.map((s) => ({ device_id: 'box', port_id: 'out-xlr3', socket: s })) });
  const buses = [
    { id: 'b1', channel_number: 1, source_label: 'Main', mode: 'stereo', out_endpoints: [ep(3, 4), ep(9, 10)] },
    { id: 'b2', channel_number: 2, source_label: 'Aux', mode: 'mono', out_endpoints: [] },
    { id: 'b3', channel_number: 3, source_label: 'IEM', mode: 'stereo', out_endpoints: [ep(7)] },
  ];
  const tiles = softPatchTiles(buses, { mode: 'bus', deviceNames: names });
  expect(tiles.map((t) => [t.routing, t.modeBadge, t.endpoints, t.shortage, t.patched])).toEqual([
    ['AR2412 · 3–4 +1', 'ST', 2, false, true],
    ['—', 'M', 0, false, false],
    ['AR2412 · 7', 'ST', 1, true, true], // a stereo bus with one socket needs two
  ]);
  expect(busRoutingShort(buses[0], names).title).toBe('AR2412 · Out 3–4  ·  AR2412 · Out 9–10');
  expect(tiles.every((t) => t.pair === null && t.shared === 0)).toBe(true);
});


test('the console signature changes with everything the panel shows, and only with that', async () => {
  const { consoleSignatureOf } = await import('../../src/utils/workspace');
  const list = { id: 'L', attributes: { fader_layout: { '1:A:1': 'c1' }, dca_config: {}, fx_config: [] } };
  const channels = [{ id: 'c1', name: 'Kick', attributes: { channel_number: 1, dsp_source: null }, notes: 'a' }];
  const outputs = [{ id: 'o1', name: 'Mix 1', position: 1, attributes: { mode: 'mono', out_endpoints: null } }];
  const devices = [{ id: 'd1', name: 'AR2412', legacy_ref: 'device:d1', ports: [{ id: 'in-xlr3' }] }];
  const base = consoleSignatureOf(list, channels, outputs, devices);
  expect(consoleSignatureOf(list, channels, outputs, devices)).toBe(base); // stable
  const changed = (...args: unknown[]) => (consoleSignatureOf as (...a: unknown[]) => string)(...args) !== base;
  // another browser moved a fader, renamed a DCA, set up FX, installed a card
  expect(changed({ ...list, attributes: { ...list.attributes, fader_layout: { '1:A:2': 'c1' } } }, channels, outputs, devices)).toBe(true);
  expect(changed({ ...list, attributes: { ...list.attributes, dca_config: { '1': { name: 'Drums', members: [] } } } }, channels, outputs, devices)).toBe(true);
  expect(changed({ ...list, attributes: { ...list.attributes, fx_config: [{ id: 'fx1' }] } }, channels, outputs, devices)).toBe(true);
  expect(changed({ ...list, attributes: { ...list.attributes, expansion_installed: [{ id: 'dante-1' }] } }, channels, outputs, devices)).toBe(true);
  // a socket patched, a bus patched, a stagebox added, a pair linked
  expect(changed(list, [{ ...channels[0], attributes: { ...channels[0].attributes, dsp_source: { socket: 5 } } }], outputs, devices)).toBe(true);
  expect(changed(list, channels, [{ ...outputs[0], attributes: { ...outputs[0].attributes, out_endpoints: [{ id: 'e' }] } }], devices)).toBe(true);
  expect(changed(list, channels, outputs, [...devices, { id: 'd2', name: 'Box 2', legacy_ref: 'device:d2', ports: [] }])).toBe(true);
  expect(changed(list, [{ ...channels[0], attributes: { ...channels[0].attributes, is_stereo_linked: true } }], outputs, devices)).toBe(true);
  // things the panel does not show do not reload it
  expect(changed(list, [{ ...channels[0], notes: 'other' }], outputs, devices)).toBe(false);
  expect(changed(list, channels, outputs, [...devices, { id: 'p', name: 'Plot', legacy_ref: null, ports: [] }])).toBe(false);
});

test('a Stockwire product gives the device its plot box (width, depth) and its own height', () => {
  const form: Record<string, unknown> = { name: '', ports: [], width_cm: null, depth_cm: null, device_type: 'monitor' };
  fillFormFromSpecs(form, { id: 9, name: 'Wedge' }, { width_cm: 60, depth_cm: 45, height_cm: 38 });
  expect(form).toMatchObject({ width_cm: 60, depth_cm: 45, size_z_cm: 38 });
  // the box is what the canvas draws, scaled by zoom
  expect(boxFor({ attributes: { width_cm: form.width_cm, depth_cm: form.depth_cm } } as never, 2)).toEqual({ w: 120, h: 90 });
  // a product without dimensions leaves whatever the form had (here: the default box)
  const keep: Record<string, unknown> = { name: '', ports: [], width_cm: 80, depth_cm: null, device_type: 'monitor' };
  fillFormFromSpecs(keep, { id: 9, name: 'Wedge' }, {});
  expect(keep).toMatchObject({ width_cm: 80, depth_cm: null });
});

test('the plot box travels in the create body and the edit patch', () => {
  const form = deviceForm(null);
  Object.assign(form, { name: 'Wedge', device_type: 'monitor', width_cm: 60, depth_cm: 45 });
  const body = deviceCreateBody(form) as Record<string, unknown>;
  expect(body).toMatchObject({ width_cm: 60, depth_cm: 45 });
  const node = { id: 'n1', ports: [], attributes: {} } as never;
  expect(devicePatch(node, form).attributes).toMatchObject({ width_cm: 60, depth_cm: 45 });
  // cleared fields go back to the default box
  Object.assign(form, { width_cm: '', depth_cm: null });
  expect(devicePatch(node, form).attributes).toMatchObject({ width_cm: null, depth_cm: null });
  // the own height is a column, not an attribute: top level in both bodies
  Object.assign(form, { size_z_cm: 38 });
  expect(deviceCreateBody(form)).toMatchObject({ size_z_cm: 38 });
  expect(devicePatch(node, form)).toMatchObject({ size_z_cm: 38 });
  expect(devicePatch(node, form).attributes).not.toHaveProperty('size_z_cm');
});

test('a Stockwire product dragged onto the plan carries its height as the own height', () => {
  const made = deviceFromProduct({ id: 5, name: 'Sub', category: 'Speaker', width_cm: '60', depth_cm: '70', height_cm: '55,5' });
  expect(made.attributes).toMatchObject({ width_cm: 60, depth_cm: 70 });
  expect(made).toMatchObject({ size_z_cm: 55.5 });
  expect(deviceFromProduct({ id: 6, name: 'DI', category: 'DI' })).not.toHaveProperty('size_z_cm');
});


test('the socket grid carries the routed strip name, and a stereo bus socket says which side it is', async () => {
  const { portSockets, portSocketsOut, endpointShortages } = await import('../../src/utils/workspace');
  const port = { device_id: 'd1', port_id: 'in-xlr3' };
  const ins = portSockets(
    [{ device_id: 'd1', port_id: 'in-xlr3', socket: 1, dsp_source_channel_id: 'c1' }, { device_id: 'd1', port_id: 'in-xlr3', socket: 2 }],
    port,
    'dsp_source',
    new Map([['c1', 3]]),
    new Map([['c1', ' Kick ']]),
  );
  expect(ins[0]).toMatchObject({ ownerLabel: 'Ch 3', ownerName: 'Kick' });
  expect(ins[1].ownerName).toBe('');
  const outs = portSocketsOut(
    [
      { device_id: 'd1', port_id: 'out', socket: 1, out_socket_bus_id: 'b1', out_socket_side: 'L' },
      { device_id: 'd1', port_id: 'out', socket: 2, direct_out_channel_id: 'c1' },
      { device_id: 'd1', port_id: 'out', socket: 3, out_socket_bus_id: 'b2' },
    ],
    { device_id: 'd1', port_id: 'out' },
    new Map([['c1', 3]]),
    new Map([['b1', 1], ['b2', 2]]),
    { names: { channels: new Map([['c1', 'Kick']]), buses: new Map([['b1', 'IEM'], ['b2', 'Aux']]) } },
  );
  expect(outs.map((o) => o.ownerName)).toEqual(['IEM L', 'Kick', 'Aux']);
  // a one-sided endpoint is one socket by design, not a shortage of a stereo bus
  const bus = { mode: 'stereo', out_endpoints: [{ side: 'L', refs: [{ socket: 3 }] }, { refs: [{ socket: 5 }] }] };
  expect(endpointShortages(bus)).toHaveLength(1);
});


test('an LCR endpoint reads L, C, R in socket order', async () => {
  const { endpointSides } = await import('../../src/utils/workspace');
  const refs = [5, 6, 7].map((socket) => ({ device_id: 'd', port_id: 'out', socket }));
  expect(endpointSides({ refs }, 'lcr')).toBe('L 5, C 6, R 7');
  expect(endpointSides({ refs: refs.slice(0, 2) }, 'stereo')).toBe('L 5, R 6');
});

test('crew sheets: input rows carry the patched socket, universes sort by address, one-sided bus outputs say the side', async () => {
  const { crewInputRows, crewBusRows, crewUniverses, crewSocketRows } = await import('../../src/utils/crewSheets');
  const entry = {
    list: {
      channels: [
        { id: 'c2', channel_number: 2, source_label: 'Snare', phantom_power: true },
        { id: 'c1', channel_number: 1, source_label: 'Kick', input_type: 'Beta 91' },
      ],
      outputs: [{ id: 'b1', name: 'IEM', mode: 'stereo', out_endpoints: [{ side: 'L', refs: [{ device_id: 'd1', port_id: 'out', socket: 3 }] }] }],
    },
    soft_patch: {
      ports: [{ device_id: 'd1', device_name: 'Rio' }],
      channels: [{ id: 'c1', dsp_source: { device_id: 'd1', port_id: 'in', socket: 5 } }],
      sockets: [
        { key: 'k1', device_name: 'Rio', port_id: 'in', socket: 5, direction: 'in', dsp_source_channel_ids: ['c1'] },
        { key: 'k2', device_name: 'Rio', port_id: 'out', socket: 3, direction: 'out', out_socket_bus_id: 'b1', out_socket_side: 'L' },
        { key: 'k3', device_name: 'Rio', port_id: 'out', socket: 4, direction: 'out' },
      ],
    },
  };
  const rows = crewInputRows(entry);
  expect(rows.map((r) => r.number)).toEqual([1, 2]);
  expect(rows[0]).toMatchObject({ name: 'Kick', patch: 'Rio · In 5', source: 'Beta 91' });
  expect(rows[1].phantom).toBe(true);
  expect(crewBusRows(entry)[0].outputs[0]).toContain('(L)');
  expect(crewSocketRows(entry).map((r) => r.who)).toEqual(['1 Kick', 'IEM L']);
  const u = crewUniverses([
    { id: 'a', universe: 2, dmx_address: 40, footprint: 10, device_name: 'B', position: 1 },
    { id: 'b', universe: 2, dmx_address: 17, footprint: 18, device_name: 'A', position: 0 },
    { id: 'c', universe: 1, dmx_address: 1, device_name: 'C', position: 2 },
  ]);
  expect(u.map((g) => g.universe)).toEqual([1, 2]);
  expect(u[1].fixtures.map((f) => [f.name, f.range])).toEqual([['A', '17–34'], ['B', '40–49']]);
});

test('a dSnake link keeps separate input and output counts through save and edit', () => {
  const link = { ...dsnakeLinkGroup('uplink'), count_in: 24, count_out: 12 };
  const ports = portsFromGroups([link], [], 'digital_stagebox');
  // two ports, each with its own channel count
  expect(ports.map((p) => [p.direction, p.channels])).toEqual([
    ['in', 24],
    ['out', 12],
  ]);
  // and back into one link with both counts (they are not equal, so they must not be split or lost)
  expect(portGroups(ports)).toEqual([
    expect.objectContaining({ direction: 'both', connector: 'dsnake', name: 'dSnake', count_in: 24, count_out: 12 }),
  ]);
  // a lone in group (an older import) becomes a link with just its input count and still has both ports
  const lone = foldDsnakeLinks([{ direction: 'in', connector: 'dsnake', count: 40, name: 'dSnake', role: 'uplink' }]);
  expect(lone).toEqual([expect.objectContaining({ direction: 'both', count_in: 40, count_out: null })]);
  expect(portsFromGroups(lone, [], 'digital_stagebox').map((p) => p.direction)).toEqual(['in', 'out']);
  // an older "both" link with one shared count fills both sides
  expect(foldDsnakeLinks([{ direction: 'both', connector: 'dsnake', count: 16, name: 'dSnake' }])[0]).toMatchObject({ count_in: 16, count_out: 16 });
  // an empty count is empty, never a stray 0
  expect(portsFromGroups([dsnakeLinkGroup('uplink')], [], 'digital_stagebox').map((p) => p.channels)).toEqual([null, null]);
});

test('a console names its first dSnake port "dSnake" and only the second one "Expander"', () => {
  const none = [];
  // the first port of a console is plain dSnake, whatever it is for, not an Expander it cannot have yet
  expect(dsnakeDefaultName('downlink', { mixer: true, existing: none })).toBe('dSnake');
  expect(dsnakeDefaultName('downlink', { mixer: true, existing: [{ role: 'downlink' }] })).toBe('dSnake Expander');
  expect(dsnakeDefaultName('downlink', { mixer: true, existing: [{ role: 'downlink' }, { role: 'downlink' }] })).toBe('dSnake 3');
  // a monitor feed does not count toward the console's dSnake ports
  expect(dsnakeDefaultName('downlink', { mixer: true, existing: [{ role: 'monitor' }] })).toBe('dSnake');
  expect(dsnakeDefaultName('monitor', { mixer: true, existing: none })).toBe('Monitor');
  // a box names its links by what they are for; more of a kind are numbered
  expect(dsnakeDefaultName('uplink', { existing: none })).toBe('dSnake');
  expect(dsnakeDefaultName('downlink', { existing: none })).toBe('dSnake Expander');
  expect(dsnakeDefaultName('downlink', { existing: [{ role: 'downlink' }] })).toBe('dSnake Expander 2');
});

test('icon and label are turned back by exactly the item turn, whatever the angle', () => {
  // a speaker turned 180 degrees to aim at the audience keeps a readable icon and label...
  expect(uprightTurn(180)).toBe(-180);
  expect(uprightTurn(90)).toBe(-90);
  expect(uprightTurn(30)).toBe(-30);
  expect(uprightTurn(-45)).toBe(45);
  // ...and an item that is not turned is left exactly as it was
  expect(uprightTurn(0)).toBe(0);
  expect(uprightTurn(undefined)).toBe(0);
  expect(uprightTurn('nonsense')).toBe(0);
});

test('a box turned about a quarter turn is laid out with its sides swapped', () => {
  for (const turn of [90, 270, -90, 450, 60, 120]) expect(isSidewaysTurn(turn), String(turn)).toBe(true);
  for (const turn of [0, 180, 360, -180, 30, 150, undefined]) expect(isSidewaysTurn(turn), String(turn)).toBe(false);
});

test('converting a placed device into a speaker element keeps its position, turn and size', () => {
  const gear = { w: 42, h: 72, rotation: 180 };
  const centre = { x: 500, y: 300 };
  const placed = {
    canvas_x_cm: 120,
    canvas_y_cm: 80,
    canvas_rotation: 90,
    attributes: { width_cm: 55, depth_cm: 66, stack_order: 3 },
  };
  expect(convertedElementPlacement(placed, gear, centre)).toEqual({
    position_x: 120,
    position_y: 80,
    rotation: 90,
    width_cm: 55,
    depth_cm: 66,
    stack_order: 3,
  });

  // a placed device without a stored size keeps the box it was drawn with, not the type's size
  const unsized = { canvas_x_cm: 10, canvas_y_cm: 0, canvas_rotation: 0, attributes: {} };
  expect(convertedElementPlacement(unsized, gear, centre)).toEqual({
    position_x: 10,
    position_y: 0,
    rotation: 0,
    width_cm: 60,
    depth_cm: 30,
  });

  // only a device that is not on the plan yet gets the stage centre and the type's own defaults
  const unplaced = { canvas_x_cm: null, canvas_y_cm: null, attributes: {} };
  expect(convertedElementPlacement(unplaced, gear, centre)).toEqual({
    position_x: 500,
    position_y: 300,
    rotation: 180,
    width_cm: 42,
    depth_cm: 72,
  });
});

test('a duplicate keeps its level and its 3D placement (#269)', () => {
  // regression: a speaker's tilt and height moved out of attributes into these columns, and a
  // copy that only carried attributes came out level and at the default height
  const speaker = {
    domain: 'other',
    kind: 'plot_element',
    attributes: { element_type: 'speaker_main' },
    canvas_x_cm: 100,
    canvas_y_cm: 50,
    canvas_rotation: 30,
    canvas_level: 'deck',
    canvas_elevation_cm: 500,
    size_z_cm: 80,
    canvas_pitch: 10,
    canvas_roll: 90,
  };
  expect(duplicateDevicePayload(speaker, 'Main 2')).toMatchObject({
    canvas_level: 'deck',
    canvas_elevation_cm: 500,
    size_z_cm: 80,
    canvas_pitch: 10,
    canvas_roll: 90,
  });
  // unset stays unset (the type's default applies to the copy too)
  expect(duplicateDevicePayload({ domain: 'audio', kind: 'mixer', attributes: {} }, 'X')).toMatchObject({
    canvas_level: null,
    canvas_elevation_cm: null,
    size_z_cm: null,
    canvas_pitch: 0,
    canvas_roll: 0,
  });
});

import { sourceCapacity, sourceOutputs, sourcePorts } from '../../src/utils/workspace';

test('channels sharing a source get one output each, a picked one wins, and lists are separate', () => {
  const xlr = { direction: 'out', signal: 'audio', connector: 'xlr3' };
  const di = { id: 'di', ports: [{ id: 'l', ...xlr }, { id: 'r', ...xlr }] };
  const ch = (id: string, n: number, extra = {}) => ({ id, attributes: { channel_number: n, source_device_id: 'di', ...extra } });
  expect(sourceCapacity(di)).toBe(2);
  expect(sourceCapacity({ ports: [] })).toBe(1);
  expect(sourcePorts([ch('b', 2), ch('a', 1)], [di])).toEqual({ a: 'l', b: 'r' });
  expect(sourcePorts([ch('a', 1, { source_port: 'r' }), ch('b', 2)], [di])).toEqual({ a: 'r', b: 'l' });
  // a third channel on a two-output box falls back to the first output (a split); a stale pick is ignored
  expect(sourcePorts([ch('a', 1, { source_port: 'gone' }), ch('b', 2), ch('c', 3)], [di])).toEqual({ a: 'l', b: 'r', c: 'l' });
});

test('one connector group with N channels gives N outputs, and any audio out counts, not only XLR', () => {
  // a DI "2x XLR out" is ONE port with channels: 2 (regression: it used to count as one output)
  const di = { id: 'di', ports: [{ id: 'out-xlr', direction: 'out', connector: 'xlr', channels: 2 }] };
  const ch = (id: string, n: number, extra = {}) => ({ id, attributes: { channel_number: n, source_device_id: 'di', ...extra } });
  expect(sourceCapacity(di)).toBe(2);
  expect(sourcePorts([ch('b', 2), ch('a', 1)], [di])).toEqual({ a: 'out-xlr:1', b: 'out-xlr:2' });
  expect(sourcePorts([ch('a', 1, { source_port: 'out-xlr:2' }), ch('b', 2)], [di])).toEqual({ a: 'out-xlr:2', b: 'out-xlr:1' });
  // a playback device with 4 jack outs and a 2-ch XLR group: XLR first, then the rest, 6 in all
  const player = {
    id: 'di',
    ports: [
      { id: 'out-jack', direction: 'out', connector: 'trs', channels: 4 },
      { id: 'out-xlr', direction: 'out', connector: 'xlr', channels: 2 },
      { id: 'in-usb', direction: 'in', connector: 'usb' },
    ],
  };
  expect(sourceCapacity(player)).toBe(6);
  expect(sourceOutputs(player).map((o) => o.id)).toEqual([
    'out-xlr:1', 'out-xlr:2', 'out-jack:1', 'out-jack:2', 'out-jack:3', 'out-jack:4',
  ]);
});

test('native stereo inputs go at their fixed numbers; empty rows in the way are removed, others block', async () => {
  const { nativeStereoPlan, mixerImportPlan } = await import('../../src/utils/workspace');
  const gld = { dsp_inputs: { mono: 44, stereo: 2 } };
  const row = (id, n, extra = {}) => ({ id, name: extra.name || '', attributes: { channel_number: n, ...extra } });
  const mono = (n) => Array.from({ length: n }, (_, i) => row(`m${i + 1}`, i + 1, { name: `Ch ${i + 1}` }));
  const empty = (c) => !c.name && !c.attributes.source_label && !c.attributes.stereo;

  // a list that already has 1..44: both inputs are created at 45 and 47
  expect(nativeStereoPlan(mono(44), gld, empty)).toEqual({
    create: [
      { channel_number: 45, source_label: 'ST 1', stereo: true },
      { channel_number: 47, source_label: 'ST 2', stereo: true },
    ],
    move: [],
    remove: [],
    blocked: [],
  });

  // an older 48-mono GLD list: empty 45..48 make room, a named 47 blocks ST 2 only
  const old = [...mono(44), row('a', 45), row('b', 46), row('c', 47, { name: 'Vox' }), row('d', 48)];
  const plan = nativeStereoPlan(old, gld, empty);
  expect(plan.create).toEqual([{ channel_number: 45, source_label: 'ST 1', stereo: true }]);
  expect(plan.remove).toEqual(['a', 'b']);
  expect(plan.blocked.map((b) => [b.label, b.numbers, b.rows.map((r) => r.id)])).toEqual([['ST 2', [47, 48], ['c']]]);

  // stereo rows an older import put after the last channel are moved, keeping the row
  const late = [...mono(44), row('a', 45), row('b', 46), row('s1', 49, { stereo: true, source_label: 'Playback' }), row('s2', 51, { stereo: true })];
  const moved = nativeStereoPlan(late, gld, empty);
  expect(moved.move).toEqual([
    { id: 's1', from: 49, to: 45, label: 'ST 1' },
    { id: 's2', from: 51, to: 47, label: 'ST 2' },
  ]);
  expect(moved.remove).toEqual(['a', 'b']);
  expect(moved.create).toEqual([]);

  // already in place: nothing to do; a linked mono pair is not a native stereo input
  const done = [...mono(44), row('s1', 45, { stereo: true }), row('s2', 47, { stereo: true })];
  expect(nativeStereoPlan(done, gld, empty)).toEqual({ create: [], move: [], remove: [], blocked: [] });
  const linked = [row('l', 45, { stereo: true, stereo_channel: 46 })];
  expect(nativeStereoPlan(linked, gld, empty).blocked.map((b) => b.label)).toEqual(['ST 1']);
  // no stereo inputs on the profile: nothing
  expect(nativeStereoPlan([], { dsp_inputs: { mono: 32 } })).toEqual({ create: [], move: [], remove: [], blocked: [] });

  // an import never removes or moves: taken numbers are skipped, and the mono padding ignores a
  // native stereo row that is already there
  const imported = mixerImportPlan(old, [], { inputs: 48, buses: 0 }, { profile: { ...gld, bus_pool: { total_slots: 30 } } });
  expect(imported.channels).toEqual([]);
  expect(imported.stereoSkipped).toBe(2); // told to the user, who uses "Add stereo inputs"
  const onlySt1 = mixerImportPlan([row('s1', 45, { stereo: true })], [], { inputs: 48, buses: 0 }, { profile: { ...gld, bus_pool: { total_slots: 30 } } });
  expect(onlySt1.channels).toHaveLength(45);
  expect(onlySt1.channels.at(-1)).toEqual({ channel_number: 47, source_label: 'ST 2', stereo: true });
  expect(onlySt1.channels.slice(0, 44).map((c) => c.channel_number)).toEqual(Array.from({ length: 44 }, (_, i) => i + 1));
  expect(onlySt1.stereoSkipped).toBe(0);
  // the mono padding stays inside 1..44: a channel 40 in a short list is not pushed past, and
  // the padding never lands on the stereo inputs' numbers
  const short = [...mono(10), row('x', 40, { name: 'Talkback' })];
  const padded = mixerImportPlan(short, [], { inputs: 48, buses: 0 }, { profile: { ...gld, bus_pool: { total_slots: 30 } } });
  const numbers = padded.channels.map((c) => c.channel_number);
  expect(numbers.filter((n) => n <= 44)).toEqual([...Array.from({ length: 29 }, (_, i) => i + 11), 41, 42, 43, 44].filter((n) => n !== 40));
  expect(padded.channels.filter((c) => c.stereo).map((c) => c.channel_number)).toEqual([45, 47]);
  // a re-import onto a list from another console (CQ stereo rows at 17 / 19) never duplicates a number
  const fromCq = [...mono(16), row('s1', 17, { stereo: true }), row('s2', 19, { stereo: true })];
  const reimport = mixerImportPlan(fromCq, [], { inputs: 48, buses: 0 }, { profile: { ...gld, bus_pool: { total_slots: 30 } } });
  const all = [...fromCq.map((c) => c.attributes.channel_number), ...reimport.channels.map((c) => c.channel_number)];
  expect(new Set(all).size).toBe(all.length);

  // a stray stereo row already on an input's numbers is the one moved there
  const stray = [...mono(39), row('s40', 40, { stereo: true }), row('s46', 46, { stereo: true })];
  expect(nativeStereoPlan(stray, gld, empty).move).toEqual([
    { id: 's46', from: 46, to: 45, label: 'ST 1' },
    { id: 's40', from: 40, to: 47, label: 'ST 2' },
  ]);
});
