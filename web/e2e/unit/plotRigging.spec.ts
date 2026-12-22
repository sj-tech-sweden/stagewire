import { test, expect } from '@playwright/test';
import { loadText, nearestOnSegment, riggingOverlay, riggingStatus, shapeOf } from '../../src/utils/plotRigging';
import { riggingPose } from '../../src/utils/scene3d';

// #383: rigging on the stage plot. A truss rated 100 kg carries three 40 kg loads (two on the plot,
// one not), a hang point has no capacity, and a rigging point with no shape works as before: it is
// not drawn, and its loads are still listed for the inspector.
const point = (id: string, name: string, attributes: object = {}) => ({ id, name, kind: 'rigging_point', domain: 'rigging', attributes });
const gear = (id: string, x: number | null) => ({ id, name: id, kind: 'other', domain: 'lighting', canvas_x_cm: x, canvas_y_cm: x == null ? null : 300, attributes: {} });

test('trusses and hang points get their capacity status; loads are tied or listed, never placed', () => {
  const devices = [
    point('truss', 'Front truss', { weight_capacity_kg: 100, trim_height_cm: 650, plot_shape: { kind: 'line', points: [[100, 200], [600, 200]] } }),
    point('motor', 'Motor A', { plot_shape: { kind: 'point', points: [[300, 100]] } }),
    point('plain', 'Spare point', { weight_capacity_kg: 500 }),
    point('broken', 'Broken', { plot_shape: { kind: 'line', points: [[1, 2]] } }),
    gear('spot1', 170),
    gear('spot2', 400),
    gear('spot3', null),
    gear('spot4', 500),
  ];
  const summary = {
    points: [
      { id: 'truss', load_kg: 120, over: true },
      { id: 'motor', load_kg: 0 },
      { id: 'plain', load_kg: 40 },
    ],
    loads: [
      { id: 'spot1', label: 'Spot 1', rigging_point_id: 'truss' },
      { id: 'spot2', label: 'Spot 2', rigging_point_id: 'truss' },
      { id: 'spot3', label: 'Spot 3', rigging_point_id: 'truss' },
      { id: 'spot4', label: 'Spot 4', rigging_point_id: 'plain' },
      { id: 'amp', label: 'Amp', rigging_point_id: null },
    ],
  };
  const out = riggingOverlay({ devices, summary });
  expect(out.shapes.map((s) => [s.name, s.kind, s.status, s.text])).toEqual([
    ['Front truss', 'line', 'over', '120 / 100 kg'],
    ['Motor A', 'point', 'unrated', '0 kg'],
  ]);
  expect(out.shapes[0].trimCm).toBe(650);
  // ties only to a point with a shape; the canvas drops the one whose load is not drawn
  expect(out.ties.map((t) => t.loadId)).toEqual(['spot1', 'spot2', 'spot3']);
  expect(out.hung.get('truss')).toEqual([
    { id: 'spot1', label: 'Spot 1', placed: true },
    { id: 'spot2', label: 'Spot 2', placed: true },
    { id: 'spot3', label: 'Spot 3', placed: false },
  ]);
  expect(out.hung.get('plain')).toEqual([{ id: 'spot4', label: 'Spot 4', placed: true }]);
  expect(out.hung.get('motor')).toEqual([]);
  // no summary yet: shapes still drawn, nothing hung
  expect(riggingOverlay({ devices, summary: null }).shapes[0].status).toBe('under');
});

test('rigging rules: thresholds, load text, shapes, the tie point', () => {
  expect(riggingStatus(79, 100)).toBe('under');
  expect(riggingStatus(80, 100)).toBe('near');
  expect(riggingStatus(100, 100)).toBe('near');
  expect(riggingStatus(101, 100)).toBe('over');
  expect(riggingStatus(50, null)).toBe('unrated');
  expect(loadText(12.34, 250)).toBe('12.3 / 250 kg');
  expect(loadText(0, null)).toBe('0 kg');
  expect(shapeOf({ attributes: { plot_shape: { kind: 'point', points: [['3', 4]] } } })).toEqual({ kind: 'point', points: [[3, 4]] });
  expect(shapeOf({ attributes: { plot_shape: null } })).toBeNull();
  expect(shapeOf({ attributes: { plot_shape: { kind: 'line', points: [[0, 0], ['x', 1]] } } })).toBeNull();
  expect(nearestOnSegment([5, 5], [0, 0], [10, 0])).toEqual([5, 0]);
  expect(nearestOnSegment([15, -3], [0, 0], [10, 0])).toEqual([10, 0]);
  expect(nearestOnSegment([1, 1], [2, 2], [2, 2])).toEqual([2, 2]);
});

test('the 3D view hangs a truss at its trim over the floor under each end', () => {
  const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  const frame = { stageX: 500, stageY: 100 };
  const surfaces = [{ id: 'ground', kind: 'floor', polygon: rect(0, 0, 2000, 1500), heights_cm: [0, 0, 0, 0] }];
  const pose = riggingPose({ kind: 'line', points: [[100, 200], [600, 200]], trimCm: 650 }, { frame, surfaces });
  expect(pose?.points.map((p) => p.position)).toEqual([
    [6, 6.5, 3],
    [11, 6.5, 3],
  ]);
  expect(pose?.points[0].floorM).toBe(0);
  // no trim: on the floor
  expect(riggingPose({ kind: 'point', points: [[0, 0]], trimCm: null }, { frame, surfaces })?.points[0].position).toEqual([5, 0, 1]);
  expect(riggingPose({ kind: 'point', points: [] }, { frame, surfaces })).toBeNull();
});
