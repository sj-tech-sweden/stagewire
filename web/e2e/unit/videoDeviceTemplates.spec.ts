import { test, expect } from '@playwright/test';
import { createPinia, setActivePinia } from 'pinia';
import {
  VIDEO_DEVICE_TEMPLATES,
  instantiateTemplate,
  templatePorts,
  videoIoSummary,
} from '../../src/utils/videoDeviceTemplates';
import {
  CONNECTOR_CHOICES,
  deviceCreateBody,
  deviceForm,
  devicePatch,
  portGroups,
  portsFromGroups,
} from '../../src/utils/workspace';
import { useFreeshowStore } from '../../src/stores/freeshow';

test('the video template catalogue has six typed templates with unique, stable port ids', () => {
  expect(VIDEO_DEVICE_TEMPLATES).toHaveLength(6);
  const ids = new Set<string>();
  const allPorts = VIDEO_DEVICE_TEMPLATES.flatMap((template) => template.ports);
  for (const template of VIDEO_DEVICE_TEMPLATES) {
    expect(template.id).toBeTruthy();
    expect(template.nameKey).toBeTruthy();
    expect(template.icon).toBeTruthy();
    expect(template.kind).toBeTruthy();
    expect(template.ports.length).toBeGreaterThan(0);
    for (const port of template.ports) {
      expect(port.id).toBeTruthy();
      expect(ids.has(port.id)).toBe(false);
      ids.add(port.id);
      expect(['in', 'out', 'both']).toContain(port.direction);
      expect(port.signal).toBe('video');
      expect(port.connector).toBeTruthy();
    }
  }
  // Every new Port field is exercised by at least one template, so the group round-trip really
  // has metadata to preserve.
  for (const key of [
    'protocol',
    'resolution',
    'frame_rate',
    'video_role',
    'freeshow_output_id',
    'stage_layout',
  ]) {
    expect(allPorts.some((port) => (port as unknown as Record<string, unknown>)[key])).toBe(true);
  }
  const connectors = new Set(allPorts.map((port) => port.connector));
  for (const value of ['sdi', 'hdmi', 'ndi', 'usb-c', 'srt']) {
    expect(connectors.has(value)).toBe(true);
  }
  expect(allPorts.some((port) => port.direction === 'both')).toBe(true);
});

test('instantiateTemplate builds a GraphDeviceCreate with typed ports and a FreeShow binding', () => {
  const playback = VIDEO_DEVICE_TEMPLATES.find((template) => template.id === 'freeshow-playback')!;
  const body = instantiateTemplate(playback, 'Freeshow Machine');
  expect(body.domain).toBe('video');
  expect(body.kind).toBe(playback.kind);
  expect(body.name).toBe('Freeshow Machine');
  expect(body.ports).toHaveLength(playback.ports.length);
  expect(body.ports[0]).toMatchObject({
    signal: 'video',
    connector: 'ndi',
    protocol: 'NDI',
    video_role: 'playback',
    freeshow_output_id: 'PGM',
    stage_layout: 'Stage',
  });
  expect(body.attributes.video_template).toBe('freeshow-playback');
  expect(body.attributes.freeshow).toMatchObject({ output_id: 'PGM', stage_layout: 'Stage' });

  // A template without a binding must not emit an empty one (Link would plan a bogus endpoint).
  const camera = VIDEO_DEVICE_TEMPLATES.find((template) => template.id === 'camera')!;
  expect(instantiateTemplate(camera, 'Cam 1').attributes.freeshow).toBeUndefined();

  // Fresh copies: editing a created device's ports never mutates the shared catalogue.
  body.ports[0].label = 'edited by the dialog';
  expect(templatePorts(playback)[0].label).not.toBe('edited by the dialog');
});

test('the connector-group round-trip preserves every typed video port field', () => {
  const playback = VIDEO_DEVICE_TEMPLATES.find((template) => template.id === 'freeshow-playback')!;
  const groups = portGroups(templatePorts(playback));
  const roundTripped = portsFromGroups(groups, [], playback.kind);
  const ndi = roundTripped.find((port) => port.connector === 'ndi');
  expect(ndi).toMatchObject({
    protocol: 'NDI',
    resolution: '1080p',
    frame_rate: '50',
    video_role: 'playback',
    freeshow_output_id: 'PGM',
    stage_layout: 'Stage',
  });
  // Legacy ports must not gain null keys for the new fields when saved back.
  const legacy = portsFromGroups([{ direction: 'out', connector: 'SDI', count: 2 }], [], 'camera');
  expect(legacy[0]).not.toHaveProperty('protocol');
  expect(legacy[0]).not.toHaveProperty('video_role');
  expect(legacy[0]).not.toHaveProperty('freeshow_output_id');
});

test('portGroups does not fold ports that differ only in video metadata', () => {
  const base = { signal: 'video', connector: 'sdi', channels: 1, label: '' };
  const groups = portGroups([
    { id: 'a', direction: 'in', protocol: 'SDI', video_role: 'camera', ...base },
    { id: 'b', direction: 'out', protocol: 'SDI', video_role: 'pgm', ...base },
  ]);
  // Same connector/count/name/role but different video_role => they stay two separate groups.
  expect(groups).toHaveLength(2);
  expect(groups.map((group) => group.video_role)).toEqual(['camera', 'pgm']);
});

test('the new video transports are selectable connectors', () => {
  for (const value of ['ndi', 'usb-c', 'srt', 'displayport']) {
    expect(CONNECTOR_CHOICES.find((choice) => choice.value === value)).toBeTruthy();
  }
});

test('the FreeShow binding editor seeds, merges and saves attributes.freeshow', () => {
  const node = {
    name: 'Freeshow Machine',
    kind: 'computer',
    notes: '',
    ports: [],
    freeshow: { output_id: 'PGM', stage_layout: 'Stage', show_name: 'Sunday' },
    attributes: { custom: 'keep', weight_kg: 2 },
  };
  const form = deviceForm(node);
  expect(form.freeshow).toEqual({ output_id: 'PGM', stage_layout: 'Stage', show_name: 'Sunday' });
  form.freeshow.show_name = 'Christmas';
  const patch = devicePatch(node, form);
  expect(patch.attributes.freeshow).toEqual({
    output_id: 'PGM',
    stage_layout: 'Stage',
    show_name: 'Christmas',
  });
  // Merge, not replace: unknown existing attributes are left for the server to keep.
  expect(patch.attributes).not.toHaveProperty('custom');
  expect(deviceCreateBody(form).attributes.freeshow).toMatchObject({ output_id: 'PGM', stage_layout: 'Stage' });

  // A device with no binding and an untouched form emits no freeshow key at all.
  const plainForm = deviceForm({ name: 'Mic', kind: 'other', ports: [], attributes: {} });
  expect(devicePatch({ attributes: {}, ports: [] }, plainForm).attributes).not.toHaveProperty('freeshow');
  expect(deviceCreateBody(plainForm)).not.toHaveProperty('attributes');
  // The raw attributes.freeshow path (no top-level projection) is seeded too.
  expect(
    deviceForm({ name: 'Cam', kind: 'camera', ports: [], attributes: { freeshow: { output_id: 'out-1' } } }).freeshow,
  ).toMatchObject({ output_id: 'out-1' });
});

test('videoIoSummary derives per-port rows from the live graph and counts video edges', () => {
  const devices = [
    {
      id: 'd1',
      name: 'Switcher',
      domain: 'video',
      ports: [
        { id: 'p1', direction: 'in', signal: 'video', connector: 'sdi', protocol: 'SDI', video_role: 'camera' },
        { id: 'p2', direction: 'out', signal: 'video', connector: 'sdi', protocol: 'SDI', video_role: 'pgm' },
        { id: 'p3', direction: 'out', signal: 'audio', connector: 'xlr3' },
      ],
    },
    { id: 'd2', name: 'Mic', ports: [{ id: 'p4', direction: 'out', signal: 'audio', connector: 'xlr3' }] },
  ];
  const edges = [
    { id: 'e1', signal: 'video', src_device_id: 'd1', src_port: 'p1', dst_device_id: 'd2', dst_port: 'p4' },
    { id: 'e2', signal: 'audio', src_device_id: 'd2', src_port: 'p4', dst_device_id: 'd1', dst_port: 'p3' },
  ];
  const rows = videoIoSummary(devices, edges);
  expect(rows).toHaveLength(2);
  expect(rows[0]).toMatchObject({ deviceId: 'd1', portId: 'p1', protocol: 'SDI', videoRole: 'camera', connections: 1 });
  expect(rows[1]).toMatchObject({ portId: 'p2', connections: 0 });
});

test('the freeshow store applies realtime readiness and compact observer status', () => {
  setActivePinia(createPinia());
  const store = useFreeshowStore();
  expect(store.readinessFor('job-1')).toBeNull();
  // A warning code can be any string (a newer Link may invent one); the store keeps it verbatim.
  const payload = {
    job_id: 'job-1',
    utility_id: 'util-1',
    reachable: false,
    shows: [{ id: 's1', name: 'Sunday' }],
    outputs: [{ id: 'out-1', present: true }],
    variables: 12,
    warnings: [{ code: 'brand_new_code', message: 'Something new', device_id: null }],
    error: '',
    updated_at: 123,
  };
  store.apply({ type: 'freeshow.readiness', payload });
  expect(store.readinessFor('job-1')).toMatchObject({ reachable: false, variables: 12 });
  expect(store.readinessFor('job-1').warnings[0].code).toBe('brand_new_code');
  expect(store.utilityStatusFor('util-1')).toMatchObject({ reachable: false, warnings: 1 });

  // The observer event carries a warning_count, not the full list.
  store.apply({
    type: 'freeshow.status',
    payload: { utility_id: 'util-1', job_id: 'job-1', reachable: true, warning_count: 3 },
  });
  expect(store.utilityStatusFor('util-1')).toMatchObject({ reachable: true, warnings: 3 });

  store.reset('job-1');
  expect(store.readinessFor('job-1')).toBeNull();
  expect(store.utilityStatusFor('util-1')).toMatchObject({ reachable: true });
});
