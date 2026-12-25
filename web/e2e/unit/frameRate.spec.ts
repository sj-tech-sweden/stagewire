import { test, expect } from '@playwright/test';
import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { askRate, frameAverage, nextPixelRatio, shouldPauseShadows } from '../../src/utils/frameRate';
import { mergeByMaterial, performerFigure } from '../../src/utils/performerFigure';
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

test('shadows pause only once the fewest pixels are still too slow', () => {
  expect(shouldPauseShadows(0.75, 60, 2.75)).toBe(true);
  expect(shouldPauseShadows(1.5, 60, 2.75)).toBe(false); // first draw fewer pixels
  expect(shouldPauseShadows(1, 30, 1)).toBe(false); // fast enough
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
