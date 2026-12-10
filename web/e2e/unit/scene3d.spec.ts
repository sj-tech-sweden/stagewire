import { test, expect } from '@playwright/test';
import { objectPose, sceneCentre, surfaceTriangles } from '../../src/utils/scene3d';
import { defaultElevation, elevationOf, legacyMount, sizeZOf, topOf } from '../../src/utils/placement';

// #269 phase 4: where each object sits in 3D, and the surfaces as triangles for the viewer.

const rect = (x: number, y: number, w: number, h: number) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const frame = { width: 2000, height: 1500, stageX: 500, stageY: 100 };
const surfaces = [
  { id: 'ground', kind: 'floor', polygon: rect(0, 0, 2000, 1500), heights_cm: [0, 0, 0, 0] },
  { id: 'deck', kind: 'floor', polygon: rect(500, 100, 1000, 600), heights_cm: [100, 100, 100, 100], solid_below: true },
  { id: 'roof', kind: 'roof', polygon: rect(0, 0, 2000, 1500), heights_cm: [600, 600, 900, 900] },
];

test('placement defaults mirror the API (graph/placement.py)', () => {
  const main = { kind: 'plot_element', attributes: { element_type: 'speaker_main' } };
  expect(sizeZOf(main)).toBe(60);
  expect(defaultElevation(main)).toBe(170); // the old 2 m centre height
  expect(elevationOf(main)).toBe(170);
  expect(legacyMount(main)).toBe(0); // not set
  const placed = { ...main, canvas_elevation_cm: 300, size_z_cm: 80 };
  expect(legacyMount(placed)).toBe(340);
  expect(topOf(placed)).toBe(380);
  // a sub's default centre is the acoustics' 40 cm (bottom 10 cm), not the floor
  expect(defaultElevation({ kind: 'plot_element', attributes: { element_type: 'speaker_sub' } })).toBe(10);
  expect(sizeZOf({ kind: 'mixer', attributes: {} })).toBe(50);
  expect(elevationOf({ kind: 'mixer', attributes: {} })).toBe(0);
});

test('an object on the deck stands on it, turned by yaw, pitch and roll', () => {
  // a 60 x 60 element at stage (100, 100): its centre is at venue (630, 230), on the deck
  const wedge = {
    kind: 'plot_element',
    attributes: { element_type: 'speaker_main', width_cm: 60, height_cm: 60 },
    canvas_x_cm: 100,
    canvas_y_cm: 100,
    canvas_rotation: 90,
    canvas_elevation_cm: 0,
    size_z_cm: 40,
    canvas_pitch: -30,
    canvas_roll: 90,
  };
  const pose = objectPose(wedge, { frame, surfaces })!;
  expect(pose.floorCm).toBe(100);
  expect(pose.bottomCm).toBe(100);
  expect(pose.position[1]).toBeCloseTo(1.2); // deck 1 m + half of 0.4 m
  expect(pose.size).toEqual([0.6, 0.4, 0.6]);
  expect(pose.order).toBe('YXZ');
  expect(pose.rotation[0]).toBeCloseTo((30 * Math.PI) / 180); // pitch up 30 = +x in three
  expect(pose.rotation[1]).toBeCloseTo((-90 * Math.PI) / 180);
  expect(pose.rotation[2]).toBeCloseTo((-90 * Math.PI) / 180);
  // not on the plan: no pose
  expect(objectPose({ kind: 'mixer', canvas_x_cm: null, canvas_y_cm: null }, { frame, surfaces })).toBeNull();
});

test('a sloped roof becomes sloped triangles', () => {
  const tri = surfaceTriangles(surfaces[2]);
  expect(tri.indices.length).toBe(6); // a quad: two triangles
  // corner heights in metres on three's y axis
  expect([tri.positions[1], tri.positions[7]]).toEqual([6, 9]);
  expect(sceneCentre(frame, surfaces)).toEqual([10, 4.5, 7.5]);
});
