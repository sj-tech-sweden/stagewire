import { test, expect } from '@playwright/test';
import { heightOfItem } from '@sj-tech-sweden/3d-models/items';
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
  expect(sizeZOf({ kind: 'mixer', attributes: {} })).toBe(heightOfItem('mixer'));
  expect(sizeZOf({ kind: 'plot_element', attributes: { element_type: 'grand_piano' } })).toBe(heightOfItem('grand_piano'));
  expect(sizeZOf({ kind: 'plot_element', attributes: { element_type: 'custom' } })).toBe(50);
  // what has a lens or a lamp keeps the height that its picture or beam was planned with
  expect(sizeZOf({ kind: 'plot_element', attributes: { element_type: 'projector' } })).toBe(50);
  expect(sizeZOf({ kind: 'camera', attributes: {} })).toBe(50);
  // a device is as high as the gear it is drawn like
  expect(sizeZOf({ kind: 'analog_stagebox', attributes: {} })).toBe(heightOfItem('stagebox'));
  // a screen with no stored picture height stands 2 m tall, as the API's DEFAULT_SIZE_Z_CM says
  expect(sizeZOf({ kind: 'plot_element', attributes: { element_type: 'screen' } })).toBe(200);
  expect(elevationOf({ kind: 'mixer', attributes: {} })).toBe(0);
});

test('an object on the deck stands on it, turned by yaw, pitch and roll', () => {
  // a 60 x 60 element at stage (100, 100): its centre is at venue (630, 230), on the deck
  const wedge = {
    kind: 'plot_element',
    attributes: { element_type: 'speaker_main', width_cm: 60, depth_cm: 60 },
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
  // small gear keeps its real size: only the plan draws it bigger, so that it can be hit
  const di = { kind: 'plot_element', attributes: { element_type: 'di', width_cm: 12, depth_cm: 10 }, canvas_x_cm: 0, canvas_y_cm: 0 };
  expect(objectPose(di, { frame, surfaces })?.size).toEqual([0.12, heightOfItem('di') / 100, 0.1]);
  expect(objectPose({ kind: 'mixer', canvas_x_cm: null, canvas_y_cm: null }, { frame, surfaces })).toBeNull();
});

test('a sloped roof becomes sloped triangles', () => {
  const tri = surfaceTriangles(surfaces[2]);
  expect(tri.indices.length).toBe(6); // a quad: two triangles
  // corner heights in metres on three's y axis
  expect([tri.positions[1], tri.positions[7]]).toEqual([6, 9]);
  expect(sceneCentre(frame, surfaces)).toEqual([10, 4.5, 7.5]);
});

// --- walls and views (camera / projector) ---------------------------------------------------------

import { cameraFov, projectorFov, viewRays, wallQuads } from '../../src/utils/scene3d';
import { CAMERA_PRESETS, PROJECTOR_PRESETS, missingCameraSpecs, missingProjectorSpecs, presetValues } from '../../src/utils/opticsPresets';

const cross = (a: number[], b: number[]) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const sub = (a: number[], b: number[]) => a.map((v, i) => v - b[i]);
const dot = (a: number[], b: number[]) => a.reduce((s, v, i) => s + v * b[i], 0);

test('walls run round the venue outline up to the roof and face inwards', () => {
  const quads = wallQuads({ width: 2000, height: 1500, venueW: 2000, venueH: 1500 }, surfaces);
  // 1 m pieces: 20 + 15 + 20 + 15
  expect(quads.length).toBe(70);
  const inside = [10, 3, 7.5];
  for (const [q0, q1, q2] of quads) {
    // a front face (counter-clockwise from the viewer) has its normal towards the viewer
    expect(dot(cross(sub(q1, q0), sub(q2, q0)), sub(inside, q0))).toBeGreaterThan(0);
  }
  // the roof slopes from 6 m (y = 0) to 9 m (y = 15 m): the back wall is 6 m, the front 9 m tall
  const back = quads.find((q) => q[0][2] === 0 && q[1][2] === 0)!;
  expect(back[3][1]).toBeCloseTo(6, 1);
  const front = quads.find((q) => q[0][2] === 15 && q[1][2] === 15)!;
  expect(front[3][1]).toBeCloseTo(9, 1);
  // no venue outline: no walls
  expect(wallQuads({ width: 0, height: 0 }, [])).toEqual([]);
});

test('a view points out of the front, turned by yaw, pitch and roll', () => {
  const fov = cameraFov({ sensor_width_mm: 36, focal_min_mm: 36 })!;
  expect(fov.h).toBeCloseTo(53.13, 1);
  expect(fov.v).toBeLessThan(fov.h); // 16:9 video
  const base = { position: [0, 2, 0], size: [0.4, 0.3, 0.4], order: 'YXZ' };
  const level = viewRays({ ...base, rotation: [0, 0, 0] }, fov);
  expect(level.centre[2]).toBeCloseTo(-1); // up the plan
  expect(level.origin).toEqual([0, 2, -0.2]); // the middle of its front face
  // yaw 90 on the plan (clockwise) faces +x
  const right = viewRays({ ...base, rotation: [0, -Math.PI / 2, 0] }, fov);
  expect(right.centre[0]).toBeCloseTo(1);
  // pitch 30 (front down) looks down
  const down = viewRays({ ...base, rotation: [(-30 * Math.PI) / 180, 0, 0] }, fov);
  expect(down.centre[1]).toBeCloseTo(-0.5);
  // on its side (roll 90) the wide side of the frame is up and down
  const spread = (r: { corners: number[][] }, i: number) => Math.max(...r.corners.map((c) => c[i])) - Math.min(...r.corners.map((c) => c[i]));
  expect(spread(level, 0)).toBeGreaterThan(spread(level, 1));
  const side = viewRays({ ...base, rotation: [0, 0, -Math.PI / 2] }, fov);
  expect(spread(side, 1)).toBeGreaterThan(spread(side, 0));
  expect(level.border.length).toBe(32);
  // a 1.0 throw throws a 1 m wide image from 1 m away
  expect(Math.tan((projectorFov(1, 16 / 9)!.h * Math.PI) / 360) * 2).toBeCloseTo(1);
});

test('optics presets fill what a view needs, and a missing spec is named', () => {
  expect(missingCameraSpecs({})).toEqual(['sensor_width_mm', 'focal_min_mm']);
  expect(missingProjectorSpecs({})).toEqual(['throw_ratio_min']);
  for (const preset of CAMERA_PRESETS) {
    const values = presetValues(preset, ['sensor_width_mm', 'focal_min_mm', 'focal_max_mm', 'max_distance_m']);
    expect(missingCameraSpecs(values)).toEqual([]);
    expect(values.focal_max_mm).toBeGreaterThanOrEqual(values.focal_min_mm);
  }
  for (const preset of PROJECTOR_PRESETS) {
    const values = presetValues(preset, ['throw_ratio_min', 'throw_ratio_max', 'image_aspect_ratio']);
    expect(missingProjectorSpecs(values)).toEqual([]);
    expect(values.throw_ratio_max).toBeGreaterThanOrEqual(values.throw_ratio_min);
    expect([1.78, 1.6]).toContain(values.image_aspect_ratio);
  }
});

import { opticalViews } from '../../src/utils/opticalViews';

test('the cameras and projectors on the plot list what their views still need', () => {
  const el = (id: string, type: string) => ({ id, kind: 'plot_element', name: id, attributes: { element_type: type, label: id }, canvas_x_cm: 0, canvas_y_cm: 0 });
  const devices = [
    el('cam', 'camera'),
    el('proj', 'projector'),
    el('mic', 'microphone'),
    { id: 'body', kind: 'camera', name: 'Body', attributes: {} },
    { id: 'beamer', kind: 'projector', name: 'Beamer', attributes: { throw_ratio_min: 1.2 } },
  ];
  const link = (from: string, to: string) => ({ id: `${from}-${to}`, signal: 'link', src_device_id: from, dst_device_id: to, attributes: { role: 'device', legacy_target: to } });
  const views = opticalViews(devices, [link('cam', 'body'), link('proj', 'beamer')], {
    cam: { sensor_width_mm: 8.8, focal_min_mm: null },
  });
  expect(views.map((v) => [v.name, v.kind, v.linked, v.missing])).toEqual([
    ['cam', 'camera', true, ['focal_min_mm']],
    ['proj', 'projector', true, []],
  ]);
  // nothing linked: the view says so
  expect(opticalViews([el('cam', 'camera')], [], {})[0]).toMatchObject({ linked: false, missing: ['sensor_width_mm', 'focal_min_mm'] });
});

import { formatAspect, parseAspect } from '../../src/utils/opticsPresets';

test('an image shape is typed as 16:9 and stored as width ÷ height', () => {
  expect(parseAspect('16:9')).toBe(1.78);
  expect(parseAspect('16/10')).toBe(1.6);
  expect(parseAspect('4 : 3')).toBe(1.33);
  expect(parseAspect('1,85')).toBe(1.85);
  expect(parseAspect(2.3999)).toBe(2.4);
  for (const bad of ['', 'wide', '0:9', '-1', null]) expect(parseAspect(bad as any)).toBeNull();
  expect(formatAspect(16 / 9)).toBe('16:9'); // an older 1.7778 reads as what it is
  expect(formatAspect(1.6)).toBe('16:10');
  expect(formatAspect(1.85)).toBe('1.85');
  expect(formatAspect(null)).toBe('');
});
