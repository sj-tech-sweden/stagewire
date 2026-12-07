import { test, expect } from '@playwright/test';
import {
  splitGroupChannel,
  shureChannelRow,
  normalizeShureStatus,
  shureObservedSnapshot,
} from '../../src/utils/shureStatus';

// Phase 4 (issue #198): Link reports GROUP_CHAN as ONE combined string. The panel and the
// snapshot saved into attributes.shure.observed must split it the same way.

test('splitGroupChannel handles combined, spaced and bare values', () => {
  expect(splitGroupChannel('G:12')).toEqual({ group: 'G', channel: '12' });
  expect(splitGroupChannel('h 7')).toEqual({ group: 'H', channel: '7' });
  expect(splitGroupChannel('J-3')).toEqual({ group: 'J', channel: '3' });
  expect(splitGroupChannel('12')).toEqual({ group: '', channel: '12' });
  expect(splitGroupChannel('')).toEqual({ group: '', channel: '' });
  expect(splitGroupChannel(null)).toEqual({ group: '', channel: '' });
});

test('shureChannelRow normalises one Link channel row', () => {
  const row = shureChannelRow({
    channel: 2,
    frequency_mhz: 614.125,
    group_channel: 'G:12',
    audio_lvl: 42,
    rf_lvl: 90,
    chan_name: 'VOX 2',
    encryption: true,
    dante: false,
  });
  expect(row.group).toBe('G');
  expect(row.channel_number).toBe('12');
  expect(row.frequency_mhz).toBe(614.125);
  expect(row.encryption).toBe(true);
});

test('normalizeShureStatus keeps unknown Link fields and shapes known ones', () => {
  const status = normalizeShureStatus({
    job_id: 'job-1',
    utility_id: 'util-1',
    receivers: [
      {
        device_id: 'rx-1',
        reachable: true,
        model: 'ULXD4Q',
        rf_band: 'G50',
        firmware: '1.2.3',
        channels: [{ channel: 1, group_channel: 'G:12', future_field: 'kept' }],
      },
    ],
    names: [{ channel_number: 1, name: 'Vox', status: 'ok' }],
    extra_from_newer_link: true,
  });
  expect(status.receivers).toHaveLength(1);
  expect(status.receivers[0].channels[0].future_field).toBe('kept');
  expect(status.receivers[0].channels[0].group).toBe('G');
  expect(status.names).toHaveLength(1);
  expect(status.error).toBe('');
  expect(status.updatedAt).toBeGreaterThan(0);
});

test('shureObservedSnapshot only carries visible per-receiver fields', () => {
  const status = normalizeShureStatus({
    receivers: [
      {
        device_id: 'rx-1',
        ip: '192.168.1.50',
        reachable: true,
        model: 'ULXD4Q',
        rf_band: 'G50',
        firmware: '1.2.3',
        channels: [{ channel: 1, group_channel: 'G:12', frequency_mhz: 614.125 }],
      },
    ],
  });
  const snapshot = shureObservedSnapshot(status.receivers[0]);
  expect(snapshot.device_id).toBe('rx-1');
  expect(snapshot.channels[0].group).toBe('G');
  expect(snapshot.channels[0].channel_number).toBe('12');
  expect(snapshot.channels[0].frequency_mhz).toBe(614.125);
  expect(snapshot.observed_at).toBeUndefined(); // added server-side
});
