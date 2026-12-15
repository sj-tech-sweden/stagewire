import { test, expect } from '@playwright/test';
import { elementFromNode, elementsFromGraph, splitElementChanges } from '../../src/utils/graphLegacy';

const node = (over = {}) => ({
  id: 'n1',
  job_id: 'j',
  kind: 'plot_element',
  legacy_ref: 'stage_plot_elements:e1',
  created_at: '2026-01-01',
  canvas_x_cm: 10,
  canvas_y_cm: 20,
  canvas_rotation: 90,
  attributes: { element_type: 'speaker_main', label: 'Main L', width_cm: 40, coverage_angle_h: 60 },
  ...over,
});

test('a plot element node is shown with its legacy id, geometry and linked legacy ids', () => {
  const element = elementFromNode(node(), { channel: 'ch1', output_point: 'op1' });
  expect(element).toMatchObject({
    id: 'e1',
    element_type: 'speaker_main',
    label: 'Main L',
    position_x: 10,
    position_y: 20,
    rotation: 90,
    width_cm: 40,
    depth_cm: 60,
    coverage_angle_h: 60,
    linked_channel_id: 'ch1',
    linked_output_point_id: 'op1',
    linked_device_id: null,
    power_node_id: null,
  });
});

test('an element owns several channels: the node list wins, else every channel link edge', () => {
  const kit = node({ attributes: { element_type: 'drum_kit', linked_channel_ids: ['kick', 'snare', 'kick'] } });
  expect(elementFromNode(kit, { channel: 'other' })).toMatchObject({
    linked_channel_ids: ['kick', 'snare'],
    linked_channel_id: 'kick',
  });
  const edges = ['c1', 'c2'].map((target) => ({
    signal: 'link',
    src_device_id: 'n1',
    attributes: { role: 'channel', legacy_target: target },
  }));
  const [fromEdges] = elementsFromGraph([node()], edges);
  expect(fromEdges.linked_channel_ids).toEqual(['c1', 'c2']);
  expect(fromEdges.linked_channel_id).toBe('c1');
});

test('a native element keeps an imported legacy id and otherwise uses its node id', () => {
  const imported = node({ legacy_ref: null, attributes: { legacy_id: 'e9', element_type: 'stage' } });
  expect(elementFromNode(imported).id).toBe('e9');
  const fresh = node({ legacy_ref: null, attributes: { element_type: 'stage' } });
  expect(elementFromNode(fresh).id).toBe('n1');
});

test('elements come from plot_element nodes only, with links read from the link edges', () => {
  const devices = [node(), { id: 'd', kind: 'mixer', legacy_ref: 'device:d1', attributes: {} }];
  const edges = [
    { signal: 'link', src_device_id: 'n1', attributes: { role: 'device', legacy_target: 'd1' } },
    { signal: 'audio', src_device_id: 'n1', attributes: { legacy_target: 'ignored' } },
  ];
  const elements = elementsFromGraph(devices, edges);
  expect(elements.map((e) => [e.id, e.linked_device_id])).toEqual([['e1', 'd1']]);
});

test('a hung element shows the legacy id of its rigging point node', () => {
  const point = { id: 'p-node', legacy_ref: 'rigging_points:p1', attributes: {} };
  const hung = node({ attributes: { element_type: 'custom', rigging_point_id: 'p-node' } });
  const element = elementFromNode(hung, {}, new Map([['p-node', point]]));
  expect(element.rigging_point_id).toBe('p1');
});

test('an element edit is split into node changes and links', () => {
  expect(
    splitElementChanges({
      label: 'Vox',
      position_x: 5,
      rotation: 45,
      width_cm: 30,
      image_url: '',
      focal_mm: null,
      linked_channel_id: null,
      linked_device_id: 'd1',
    }),
  ).toEqual({
    node: {
      canvas_x_cm: 5,
      canvas_rotation: 45,
      attributes: { label: 'Vox', width_cm: 30, image_url: '', focal_mm: null },
    },
    links: { linked_channel_id: null, linked_device_id: 'd1' },
  });
  expect(splitElementChanges({ linked_video_input_id: 'v1' })).toEqual({
    node: {},
    links: { linked_video_input_id: 'v1' },
  });
});

test('preset instance fields survive the read and write whitelists', () => {
  const presetNode = node({
    attributes: {
      element_type: 'keyboard',
      preset_id: 'keyboard',
      directional: true,
      color: '#4DD0E1',
      scale: 1.5,
      stack_order: 3,
    },
  });
  expect(elementFromNode(presetNode)).toMatchObject({
    preset_id: 'keyboard',
    directional: true,
    color: '#4DD0E1',
    scale: 1.5,
    stack_order: 3,
  });
  // a saved plot without any preset field still reads neutral values (backward compatibility)
  expect(elementFromNode(node())).toMatchObject({
    preset_id: '',
    directional: false,
    color: '',
    scale: 1,
    stack_order: 0,
  });
  expect(
    splitElementChanges({
      preset_id: 'drum_kit',
      directional: false,
      color: '#F5A623',
      scale: 2,
      stack_order: 7,
    }).node,
  ).toEqual({
    attributes: { preset_id: 'drum_kit', directional: false, color: '#F5A623', scale: 2, stack_order: 7 },
  });
});

test('the acoustic inputs of a speaker are read from the node and written to its attributes', () => {
  // height and tilt live in the placement columns (#269 4e): the bottom at 4.2 m of a 60 cm main is
  // a 4.5 m centre, and the pitch is the tilt
  const speaker = node({
    attributes: { element_type: 'speaker_main', sensitivity_db: 99 },
    canvas_elevation_cm: 420,
    canvas_pitch: 12,
    canvas_roll: 90,
  });
  expect(elementFromNode(speaker)).toMatchObject({
    mount_height_cm: 450,
    tilt_deg: 12,
    canvas_roll: 90,
    coverage_angle_v: 0, // not filled in
    sensitivity_db: 99,
    rated_power_w: 0,
  });
  // a stage-plot store edit carrying them must not drop them on the way to the graph; the old
  // tilt / mount names go as attributes and the API moves them into the columns (graph/placement.py)
  const written = { mount_height_cm: 300, tilt_deg: 5, coverage_angle_v: 40, sensitivity_db: 97, rated_power_w: 800 };
  expect(splitElementChanges(written).node).toEqual({ attributes: written });
});
