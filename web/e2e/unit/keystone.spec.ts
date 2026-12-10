import { expect, test } from '@playwright/test';
import { viewRays } from '../../src/utils/scene3d';
import { imagePoint, keystoneAngles, keystoneOf, largestRect } from '../../src/utils/keystone';

// a projector at 2 m height, its front at the origin's side, throwing up the plan (-z) at a wall
// 5 m away whose face looks back at it (+z)
const pose = (pitchDeg = 0, yawDeg = 0) => ({
  position: [0, 2, 0.2],
  size: [0.4, 0.3, 0.4],
  rotation: [(-pitchDeg * Math.PI) / 180, (-yawDeg * Math.PI) / 180, 0],
  order: 'YXZ',
});
const fov = { h: 2 * Math.atan(0.5) * (180 / Math.PI), v: 2 * Math.atan(0.5 / (16 / 9)) * (180 / Math.PI) }; // throw 1.0, 16:9
const onWall = (rays: ReturnType<typeof viewRays>, z = -5) =>
  rays.corners.map((d) => {
    const t = (z - rays.origin[2]) / d[2];
    return [rays.origin[0] + d[0] * t, rays.origin[1] + d[1] * t, z];
  });

test('square to the wall: no keystone, the whole panel is used', () => {
  const rays = viewRays(pose(), fov);
  const k = keystoneOf(rays, onWall(rays), [0, 0, 1], 16 / 9)!;
  expect(k.v).toBeCloseTo(0);
  expect(k.h).toBeCloseTo(0);
  expect(k.keptPct).toBeGreaterThan(99);
  expect(k.widthM).toBeCloseTo(5, 1); // throw 1.0 from 5 m
});

test('lens shift moves the image up without keystone', () => {
  const rays = viewRays(pose(), fov, 4, { x: 0, y: 0.5 });
  const k = keystoneOf(rays, onWall(rays), [0, 0, 1], 16 / 9)!;
  expect(Math.abs(k.v)).toBeLessThan(0.01);
  expect(k.keptPct).toBeGreaterThan(99);
  // half the image height (5 / 1.78 / 2 = 1.41 m) higher than unshifted
  const centreY = k.rect.reduce((s, p) => s + p[1], 0) / 4;
  expect(centreY).toBeCloseTo(2 + 1.41, 1);
  // and a point on the image's centre maps back to the middle of the panel
  expect(imagePoint(rays, [0, centreY, -5])!.map((x) => Math.round(x * 100) / 100)).toEqual([0, 0]);
});

test('tilted up at a wall it needs vertical keystone and loses pixels to it', () => {
  // pitch is + front down, so -20 is aimed 20° up; + v = aimed up
  const rays = viewRays(pose(-20), fov);
  const k = keystoneOf(rays, onWall(rays), [0, 0, 1], 16 / 9)!;
  expect(k.v).toBeCloseTo(20, 1);
  expect(keystoneAngles([0, 0, 1], viewRays(pose(20), fov).basis)!.v).toBeCloseTo(-20, 1);
  expect(Math.abs(k.h)).toBeLessThan(0.01);
  expect(k.keptPct).toBeLessThan(95);
  expect(k.keptPct).toBeGreaterThan(60);
  // the corrected image is upright: its top edge is level
  expect(k.rect[0][1]).toBeCloseTo(k.rect[1][1], 6);
  // aimed from the side it is horizontal keystone instead
  const side = viewRays(pose(0, 25), fov);
  const hk = keystoneAngles([0, 0, 1], side.basis)!;
  expect(Math.abs(hk.h)).toBeCloseTo(25, 1);
  expect(Math.abs(hk.v)).toBeLessThan(0.01);
});

test('the largest rectangle of a shape fits inside a keystone', () => {
  // a trapezoid 4 wide at the bottom, 2 at the top, 2 tall
  const r = largestRect(
    [
      [-2, -1],
      [2, -1],
      [1, 1],
      [-1, 1],
    ],
    1,
  );
  // a square standing on the bottom edge: its top corners meet the slanted sides at s = 2
  expect(r.height).toBeCloseTo(2, 1);
  expect(r.centre[1]).toBeCloseTo(0, 1);
  expect(r.width).toBeCloseTo(r.height, 6);
});
