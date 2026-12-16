import { test, expect } from '@playwright/test';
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
  ]) {
    expect(allPorts.some((port) => (port as unknown as Record<string, unknown>)[key])).toBe(true);
  }
  const connectors = new Set(allPorts.map((port) => port.connector));
  for (const value of ['sdi', 'hdmi', 'ndi', 'usb-c', 'srt']) {
    expect(connectors.has(value)).toBe(true);
  }
  expect(allPorts.some((port) => port.direction === 'both')).toBe(true);
});

test('instantiateTemplate builds a GraphDeviceCreate with typed ports', () => {
  const playback = VIDEO_DEVICE_TEMPLATES.find((template) => template.id === 'playback-computer')!;
  const body = instantiateTemplate(playback, 'Playback 1');
  expect(body.domain).toBe('video');
  expect(body.kind).toBe(playback.kind);
  expect(body.name).toBe('Playback 1');
  expect(body.ports).toHaveLength(playback.ports.length);
  expect(body.ports[0]).toMatchObject({
    signal: 'video',
    connector: 'ndi',
    protocol: 'NDI',
    video_role: 'playback',
  });
  // The FreeShow bridge was removed (#385): no template plans a FreeShow binding any more.
  expect(body.attributes).toEqual({ video_template: 'playback-computer' });
  expect(body.ports.some((port) => 'freeshow_output_id' in port || 'stage_layout' in port)).toBe(false);

  // Fresh copies: editing a created device's ports never mutates the shared catalogue.
  body.ports[0].label = 'edited by the dialog';
  expect(templatePorts(playback)[0].label).not.toBe('edited by the dialog');
});

test('the connector-group round-trip preserves every typed video port field', () => {
  const playback = VIDEO_DEVICE_TEMPLATES.find((template) => template.id === 'playback-computer')!;
  const groups = portGroups(templatePorts(playback));
  const roundTripped = portsFromGroups(groups, [], playback.kind);
  const ndi = roundTripped.find((port) => port.connector === 'ndi');
  expect(ndi).toMatchObject({
    protocol: 'NDI',
    resolution: '1080p',
    frame_rate: '50',
    video_role: 'playback',
  });
  // Legacy ports must not gain null keys for the new fields when saved back.
  const legacy = portsFromGroups([{ direction: 'out', connector: 'SDI', count: 2 }], [], 'camera');
  expect(legacy[0]).not.toHaveProperty('protocol');
  expect(legacy[0]).not.toHaveProperty('video_role');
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

test('the device form no longer edits a FreeShow binding', () => {
  // #385 removed the bridge: the form has no freeshow sub-form, and neither a patch nor a create
  // body writes attributes.freeshow (the migration stripped stored bindings).
  const node = { name: 'Playback', kind: 'computer', notes: '', ports: [], attributes: { custom: 'keep' } };
  const form = deviceForm(node);
  expect(form).not.toHaveProperty('freeshow');
  expect(devicePatch(node, form).attributes).not.toHaveProperty('freeshow');
  expect(deviceCreateBody(form)).not.toHaveProperty('attributes');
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
