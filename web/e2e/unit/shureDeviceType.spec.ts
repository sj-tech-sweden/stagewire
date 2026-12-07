import { test, expect } from '@playwright/test';
import {
  DEVICE_TYPES,
  POWERED_AUDIO_TYPES,
  shureReceiverConfig,
  shureReceiverPorts,
  deviceForm,
  devicePatch,
} from '../../src/utils/workspace';

// Phase 6 (issue #198): wireless_receiver is a first-class device type whose extra fields
// write attributes.shure + derived out{n}/rf{n} ports, so a Device Editor row is a valid
// Shure receiver (not a half-valid generic device).

test('wireless_receiver is registered as an actively-powered audio device type', () => {
  expect(DEVICE_TYPES).toContain('wireless_receiver');
  expect(POWERED_AUDIO_TYPES.has('wireless_receiver')).toBe(true);
});

test('shureReceiverConfig normalises the receiver form', () => {
  expect(shureReceiverConfig({ shure: {} })).toEqual({
    model: '',
    ip: '',
    port: 2202,
    rf_band: '',
    channel_count: 2,
    dante: false,
    encryption: false,
  });
  expect(
    shureReceiverConfig({
      shure: {
        model: ' ULXD4Q ',
        ip: '192.168.1.50',
        port: 2202,
        rf_band: 'G50',
        channel_count: 4,
        dante: true,
        encryption: false,
      },
    }),
  ).toEqual({
    model: 'ULXD4Q',
    ip: '192.168.1.50',
    port: 2202,
    rf_band: 'G50',
    channel_count: 4,
    dante: true,
    encryption: false,
  });
});

test('shureReceiverPorts makes one XLR out and one RF in per slot', () => {
  const ports = shureReceiverPorts(3);
  expect(ports.map((p) => p.id)).toEqual(['out1', 'rf1', 'out2', 'rf2', 'out3', 'rf3']);
  expect(ports.filter((p) => p.direction === 'out')).toHaveLength(3);
  expect(ports.filter((p) => p.direction === 'in')).toHaveLength(3);
  expect(ports.find((p) => p.id === 'rf2').connector).toBeNull();
});

test('deviceForm seeds a receiver and devicePatch writes the shure bag + ports', () => {
  const node = {
    id: 'rx',
    name: 'Rack A',
    kind: 'wireless_receiver',
    attributes: {
      shure: { model: 'ULXD4Q', ip: '192.168.1.50', rf_band: 'G50', channel_count: 4 },
    },
    ports: [],
  };
  const form = deviceForm(node);
  expect(form.device_type).toBe('wireless_receiver');
  expect(form.shure.model).toBe('ULXD4Q');
  expect(form.shure.channel_count).toBe(4);

  const patch = devicePatch(node, form);
  expect(patch.attributes.shure.model).toBe('ULXD4Q');
  expect(patch.attributes.shure.channel_count).toBe(4);
  expect(patch.ports.map((p) => p.id)).toEqual([
    'out1', 'rf1', 'out2', 'rf2', 'out3', 'rf3', 'out4', 'rf4',
  ]);
});

test('devicePatch leaves non-receiver ports alone (regression guard)', () => {
  const node = { id: 'm', name: 'Mixer', kind: 'mixer', attributes: {}, ports: [] };
  const form = deviceForm(node);
  form.ports = [{ direction: 'in', connector: 'xlr3', count: 4 }];
  const patch = devicePatch(node, form);
  expect(patch.attributes.shure).toBeUndefined();
  expect(patch.ports.length).toBeGreaterThan(0);
});
