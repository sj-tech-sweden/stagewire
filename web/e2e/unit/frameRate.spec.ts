import { test, expect } from '@playwright/test';
import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { DETAIL, askRate, frameAverage, maxPixelRatio, nextDetail, nextPixelRatio, startDetail } from '../../src/utils/frameRate';
import { instanceAlike } from '../../src/utils/instanceAlike';
import { SIMPLE_PART_M, mergeByMaterial, performerFigure } from '../../src/utils/performerFigure';
import { easeSeconds } from '../../src/utils/liveLight3d';

// The 3D view's live light follows the device it runs on (Samuel, 2026-12-25): what it asks Link
// for, how it eases between updates and how many pixels it draws (utils/frameRate.js).

test('the view asks for as many DMX updates a second as the device draws frames, 10 to 30', () => {
  expect(askRate(1000 / 60)).toBe(30); // a 60 Hz screen keeping up
  expect(askRate(1000 / 120)).toBe(30); // never past what Link sends
  expect(askRate(1000 / 30)).toBe(20); // a phone at 30 frames a second
  expect(askRate(1000 / 22)).toBe(15);
  expect(askRate(1000 / 12)).toBe(10); // a struggling device still gets the old 10
  expect(askRate(0)).toBe(30);
});

test('a slow scene draws fewer pixels, a fast one goes back to the screen', () => {
  // a phone (screen ratio 2.75) at 20 fps: steps down a quarter at a time, not under 0.75
  let ratio = 2.75;
  for (let i = 0; i < 12; i += 1) ratio = nextPixelRatio(ratio, 50, 2.75);
  expect(ratio).toBe(0.75);
  // a laptop (ratio 1) never goes below its own 1
  expect(nextPixelRatio(1, 80, 1)).toBe(1);
  // in between, nothing changes; with room it climbs back to the screen and no further
  expect(nextPixelRatio(1.5, 20, 2)).toBe(1.5);
  expect(nextPixelRatio(1.5, 10, 2)).toBe(1.75);
  expect(nextPixelRatio(2, 10, 2)).toBe(2);
});

test('frame times are averaged, and beams ease over about one update', () => {
  const avg = frameAverage(3);
  avg.add(10);
  avg.add(20);
  expect(avg.full).toBe(false);
  avg.add(30);
  avg.add(40);
  expect(avg.full).toBe(true);
  expect(avg.value).toBe(30);
  avg.reset();
  expect(avg.value).toBe(0);
  expect(easeSeconds(10)).toBeCloseTo(0.07);
  expect(easeSeconds(30)).toBeCloseTo(0.0233, 3);
  expect(easeSeconds(undefined)).toBeCloseTo(0.07);
});

test('a detail level caps the pixels it draws', () => {
  // a detail level's cap: low draws at most 1.5, and a ratio over the cap comes straight down
  expect(nextPixelRatio(2, 20, 2.75, maxPixelRatio('low', 2.75))).toBe(1.5);
  expect(nextPixelRatio(1.5, 10, 2.75, maxPixelRatio('low', 2.75))).toBe(1.5);
  expect(maxPixelRatio('high', 3)).toBe(3);
});

// A figure (or a whole choir) is drawn as one mesh per material, not one per body part: the same
// shape, far fewer draw calls (each drawn again for every light that casts shadows)
test('figures are merged into one mesh per material without losing any of the shape', () => {
  const choir = new THREE.Group();
  for (let i = 0; i < 3; i += 1) {
    const singer = performerFigure(THREE, 'standing');
    singer.position.set(i * 0.6, 0, 0);
    choir.add(singer);
  }
  let parts = 0;
  let vertices = 0;
  const box = new THREE.Box3().setFromObject(choir, true);
  choir.traverse((o) => {
    if (!(o as THREE.Mesh).isMesh) return;
    parts += 1;
    const g = (o as THREE.Mesh).geometry;
    vertices += g.index ? g.index.count : g.attributes.position.count;
  });
  const merged = mergeByMaterial(THREE, choir, mergeGeometries);
  const meshes = merged.children.filter((o) => (o as THREE.Mesh).isMesh) as THREE.Mesh[];
  expect(meshes.length).toBeLessThan(parts / 10);
  expect(meshes.reduce((n, m) => n + m.geometry.attributes.position.count, 0)).toBe(vertices);
  const after = new THREE.Box3().setFromObject(merged, true);
  expect(after.min.distanceTo(box.min)).toBeLessThan(1e-6);
  expect(after.max.distanceTo(box.max)).toBeLessThan(1e-6);
  expect(meshes.every((m) => m.castShadow && m.receiveShadow)).toBe(true);
});

// Detail follows the device and the rig (Samuel, 2026-12-25): more on a powerful machine, less
// with a big rig on a small one; it starts from a guess and moves with the frame times.
test('the detail level starts from the device and the rig and moves with the frame times', () => {
  const desktop = { gpu: 'ANGLE (NVIDIA GeForce RTX 3060)', cores: 12, memoryGb: 16 };
  expect(startDetail(desktop)).toBe('high');
  expect(startDetail({ ...desktop, fixtures: 80 })).toBe('medium'); // a big rig
  expect(startDetail({ ...desktop, fixtures: 40, people: 240 })).toBe('low'); // and a huge choir
  expect(startDetail({ gpu: 'Adreno (TM) 740', cores: 8, memoryGb: 8, phone: true })).toBe('medium');
  expect(startDetail({ gpu: 'Adreno (TM) 740', phone: true, fixtures: 70 })).toBe('low');
  expect(startDetail({ gpu: 'Google SwiftShader' })).toBe('low'); // no GPU at all
  // each level draws less than the one above
  expect(DETAIL.high.casters).toBeGreaterThan(DETAIL.medium.casters);
  expect(DETAIL.low.shadowMap).toBe(0);
  expect([DETAIL.high.surfaces, DETAIL.medium.surfaces, DETAIL.low.surfaces]).toEqual(['full', 'full', 'simple']);
  // slow with the fewest pixels: one level down; still able to shed pixels: not yet
  expect(nextDetail('high', { ratio: 1, frameMs: 60, screen: 1 })).toBe('medium');
  expect(nextDetail('medium', { ratio: 0.75, frameMs: 60, screen: 2.75 })).toBe('low');
  expect(nextDetail('high', { ratio: 2, frameMs: 60, screen: 2.75 })).toBe('high');
  expect(nextDetail('low', { ratio: 1, frameMs: 90, screen: 1 })).toBe('low');
  // plenty of room with every pixel the level allows: one up, unless it already had to go down
  expect(nextDetail('low', { ratio: 1.5, frameMs: 8, screen: 2 })).toBe('medium');
  expect(nextDetail('low', { ratio: 1, frameMs: 8, screen: 2 })).toBe('low'); // pixels first
  expect(nextDetail('medium', { ratio: 2, frameMs: 8, screen: 2, wentDown: true })).toBe('medium');
  expect(nextDetail('high', { ratio: 1, frameMs: 5, screen: 1 })).toBe('high');
  // in between: stays
  expect(nextDetail('medium', { ratio: 1, frameMs: 25, screen: 1 })).toBe('medium');
});

test('simple people are the same size with far fewer vertices and no small parts', () => {
  const count = (o: THREE.Object3D) => {
    let v = 0;
    o.traverse((m) => (m as THREE.Mesh).isMesh && (v += (m as THREE.Mesh).geometry.attributes.position.count));
    return v;
  };
  const full = mergeByMaterial(THREE, performerFigure(THREE, 'singer'), mergeGeometries);
  const simple = mergeByMaterial(THREE, performerFigure(THREE, 'singer', { detail: 'simple' }), mergeGeometries, { minSize: SIMPLE_PART_M });
  expect(count(simple)).toBeLessThan(count(full) / 3);
  const a = new THREE.Box3().setFromObject(full, true);
  const b = new THREE.Box3().setFromObject(simple, true);
  expect(Math.abs(a.max.y - b.max.y)).toBeLessThan(0.03); // as tall: the head is still there
  expect(Math.abs(a.min.y - b.min.y)).toBeLessThan(0.01);
});

// A rig of the same par is one instanced mesh per part; a one-off stays as it is, and a fixture
// can be hidden (looked through) and shown again
test('items that look alike are drawn as instances in the same places', () => {
  const geometry = new THREE.BoxGeometry(0.3, 0.3, 0.3);
  const material = new THREE.MeshStandardMaterial();
  const parent = new THREE.Group();
  const items = [0, 1, 2, 3].map((i) => {
    const group = new THREE.Group();
    group.position.set(i, 5, 0);
    const object = new THREE.Group();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.userData.shared = true;
    mesh.position.y = -0.1;
    object.add(mesh);
    group.add(object);
    parent.add(group);
    return { id: `f${i}`, key: 'par|30x30x30', object };
  });
  const lone = new THREE.Group().add(Object.assign(new THREE.Mesh(geometry, material), { userData: { shared: true } }));
  parent.add(lone);
  const { hide, instanced } = instanceAlike(THREE, parent, [...items, { id: 'x', key: 'other', object: lone }]);
  expect(instanced).toBe(4);
  const inst = parent.children.find((o) => (o as THREE.InstancedMesh).isInstancedMesh) as THREE.InstancedMesh;
  expect(inst.count).toBe(4);
  expect(items.every(({ object }) => !object.parent)).toBe(true);
  expect(lone.parent).toBe(parent); // one of a kind: not instanced
  const m = new THREE.Matrix4();
  const at = new THREE.Vector3();
  inst.getMatrixAt(2, m);
  at.setFromMatrixPosition(m);
  expect(at.distanceTo(new THREE.Vector3(2, 4.9, 0))).toBeLessThan(1e-6);
  hide('f2', true);
  inst.getMatrixAt(2, m);
  expect(m.determinant()).toBe(0);
  hide('f2', false);
  inst.getMatrixAt(2, m);
  expect(at.setFromMatrixPosition(m).y).toBeCloseTo(4.9);
});
