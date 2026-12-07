import { test, expect } from '@playwright/test';
import { channelFlowTree, shureReceiverHop } from '../../src/utils/workspace';

// Phase 5 (issue #198): the Shure receiver is a REAL device hop in the signal flow,
// between the wireless transmitter and the wired Receiver -> Stagebox -> Mixer chain.
const channel = {
  id: 'ch',
  name: 'Vox',
  kind: 'channel',
  attributes: { channel_number: 1, input_type: 'wireless' },
};
const devices = [
  channel,
  { id: 'tx', name: 'Vox (TX)', kind: 'wireless_transmitter', ports: [] },
  {
    id: 'rx',
    name: 'Rack A',
    kind: 'wireless_receiver',
    ports: [
      { id: 'out1', direction: 'out', signal: 'audio', label: 'Ch 1' },
      { id: 'rf1', direction: 'in', signal: 'audio' },
    ],
  },
];
const edges = [
  {
    src_device_id: 'tx',
    dst_device_id: 'rx',
    src_port: 'out1',
    dst_port: 'rf1',
    signal: 'audio',
    attributes: { wireless_tx: true, channel_id: 'ch', receiver_channel: 1 },
  },
  {
    src_device_id: 'rx',
    dst_device_id: 'ch',
    src_port: 'out1',
    dst_port: 'in-audio',
    signal: 'audio',
    attributes: {
      channel_source: true,
      channel_id: 'ch',
      channel_receiver: true,
      receiver_channel: 1,
    },
  },
];

function labels(tree) {
  const out = [];
  let node = tree;
  while (node) {
    out.push(node.label);
    node = node.children[0];
  }
  return out;
}

test('a Shure receiver is a device hop between the transmitter and the channel', () => {
  const tree = channelFlowTree(channel, edges, devices, 'Vox', [])[0];
  expect(labels(tree)).toEqual(['Vox (TX)', 'Rack A', 'Ch 1 Vox']);

  const receiver = tree.children[0];
  expect(receiver.kind).toBe('device');
  expect(receiver.device_id).toBe('rx');
  expect(receiver.in_port).toContain('rf1');
  expect(receiver.out_port).toContain('Ch 1');
  expect(receiver.children[0].kind).toBe('channel');
});

test('without a wireless hop the flow is unchanged (regression guard)', () => {
  const plainEdges = [
    {
      src_device_id: 'rx',
      dst_device_id: 'ch',
      src_port: 'out1',
      dst_port: 'in-audio',
      signal: 'audio',
      attributes: { channel_source: true, channel_id: 'ch' },
    },
  ];
  const tree = channelFlowTree(channel, plainEdges, devices, 'Vox', [])[0];
  expect(labels(tree)).toEqual(['Rack A', 'Ch 1 Vox']);
});

test('the chain editor shows the derived TX -> receiver hop as a read-only direct line', () => {
  expect(shureReceiverHop(channel, edges, devices)).toContain('Vox (TX)');
  expect(shureReceiverHop(channel, edges, devices)).toContain('Rack A');
  expect(shureReceiverHop({ ...channel, kind: 'output' }, edges, devices)).toBeNull();
  expect(shureReceiverHop(channel, [], devices)).toBeNull();
});
