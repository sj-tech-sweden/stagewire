import { test, expect } from '@playwright/test';
import { clampOffset, contentBoundsCm, fitView, padFromBounds, zoomAround } from '../../src/utils/plotBounds';
import { frameFromJob } from '../../src/utils/plotFrame';

// A 20 x 15 m venue with a 10 x 6 m stage at (500, 100). Gear is stage-relative.
const frame = frameFromJob({
  venue_width_cm: 2000,
  venue_height_cm: 1500,
  stage_x_cm: 500,
  stage_y_cm: 100,
  stage_width_cm: 1000,
  stage_height_cm: 600,
});
const rectOf = (d: { canvas_x_cm: number; canvas_y_cm: number }) => ({ x: d.canvas_x_cm, y: d.canvas_y_cm, w: 60, h: 30 });

test('with everything inside the venue the bounds are the venue', () => {
  const b = contentBoundsCm({ frame, devices: [{ canvas_x_cm: 100, canvas_y_cm: 100 }], rectOf });
  expect(b).toEqual({ minX: 0, minY: 0, maxX: 2000, maxY: 1500 });
  expect(padFromBounds(b, frame)).toEqual({ l: 0, t: 0, r: 0, b: 0 });
});

test('an item at negative coordinates grows the bounds left and up, and a far one right and down', () => {
  const devices = [
    // stage-relative (-700, -300) is venue (-200, -200): left of and above the venue
    { canvas_x_cm: -700, canvas_y_cm: -300 },
    // venue (2100, 1600) + its 60 x 30 box: past the far corner
    { canvas_x_cm: 1600, canvas_y_cm: 1500 },
    // unplaced gear is ignored
    { canvas_x_cm: null, canvas_y_cm: null },
  ];
  const b = contentBoundsCm({ frame, devices, rectOf });
  expect(b).toEqual({ minX: -200, minY: -200, maxX: 2160, maxY: 1630 });
  // 40 cm of margin past the outermost thing on each side that grew
  expect(padFromBounds(b, frame)).toEqual({ l: 240, t: 240, r: 200, b: 170 });
  expect(padFromBounds(b, frame, 40, 200)).toEqual({ l: 440, t: 440, r: 400, b: 370 });
});

test('polygons, stairs, audience, outlets, cableways and drawn cables all count', () => {
  const poly = frameFromJob({
    venue_footprint_shape: 'custom_polygon',
    venue_footprint_polygon: [[-300, 0], [1800, -50], [1800, 1200], [0, 1200]],
    venue_stage_shape: 'custom_polygon',
    venue_stage_polygon: [[-100, 0], [900, 0], [900, 500]],
    stage_x_cm: 400,
    stage_y_cm: 100,
    audience_polygon: [[0, 1300], [1000, 1300], [1000, 1700]],
    venue_stage_stairs: [{ x: 900, y: -150, w: 120, h: 100, steps: 3, dir: 'back' }],
  });
  const b = contentBoundsCm({
    frame: poly,
    outlets: [{ x_cm: 1600, y_cm: 0 }],
    cableways: [{ id: 'w', points: [[0, 0], [0, 1700]] }],
    cables: [
      { placed: true, hidden: false, points: [[-450, 200], [100, 200]] },
      // a hidden or unplaced cable is not drawn, so it must not stretch the map
      { placed: true, hidden: true, points: [[-5000, 0]] },
      { placed: false, hidden: false, points: [[9000, 0]] },
    ],
  });
  expect(b).toEqual({
    minX: -300, // footprint corner (venue cm, negative)
    minY: -50, // stairs at stage y -150 = venue -50, and the footprint
    maxX: 2000, // outlet at stage x 1600 = venue 2000
    maxY: 1800, // cableway at stage y 1700 = venue 1800, past the audience at 1700
  });
  // stage polygon point (-100, 0) is venue 300: inside, so it does not move minX
  expect(contentBoundsCm({ frame: null })).toBeNull();
});

test('fitView puts the whole box inside the host, centred', () => {
  const b = { minX: -200, minY: -200, maxX: 2160, maxY: 1630 };
  const view = fitView(b, 375, 400, 16);
  const left = b.minX * view.zoom + view.offset.x;
  const right = b.maxX * view.zoom + view.offset.x;
  const top = b.minY * view.zoom + view.offset.y;
  const bottom = b.maxY * view.zoom + view.offset.y;
  expect(left).toBeGreaterThanOrEqual(16 - 0.5);
  expect(right).toBeLessThanOrEqual(375 - 16 + 0.5);
  expect(top).toBeGreaterThanOrEqual(0);
  expect(bottom).toBeLessThanOrEqual(400);
  // centred on the limiting (width) axis
  expect(left).toBeCloseTo(375 - right, 3);
  // a tiny plot is not blown up past 2 px/cm
  expect(fitView({ minX: 0, minY: 0, maxX: 10, maxY: 10 }, 1000, 1000).zoom).toBe(2);
});

test('zoomAround keeps the point under the anchor fixed and respects the limits', () => {
  const view = { zoom: 0.5, offset: { x: 40, y: 20 } };
  const anchor = { x: 200, y: 150 };
  const cmUnder = (v: typeof view) => ({ x: (anchor.x - v.offset.x) / v.zoom, y: (anchor.y - v.offset.y) / v.zoom });
  const next = zoomAround(view, 1.5, anchor);
  expect(next.zoom).toBeCloseTo(0.75);
  expect(cmUnder(next).x).toBeCloseTo(cmUnder(view).x);
  expect(cmUnder(next).y).toBeCloseTo(cmUnder(view).y);
  // well past the fitted view (which stops at 2), so a small plot can be zoomed into (#268)
  expect(zoomAround(view, 1000, anchor).zoom).toBe(10);
  expect(zoomAround(view, 0.0001, anchor).zoom).toBe(0.02);
});

test('clampOffset lets the plot be dragged off partly but never out of view', () => {
  const b = { minX: 0, minY: 0, maxX: 1000, maxY: 500 };
  // plot is 500 x 250 px in a 400 x 300 view; a quarter of the view (100 / 75 px) must stay covered
  const ok = clampOffset({ x: -50, y: 10 }, b, 0.5, 400, 300);
  expect(ok).toEqual({ x: -50, y: 10 });
  const flungLeft = clampOffset({ x: -2000, y: -2000 }, b, 0.5, 400, 300);
  expect(flungLeft).toEqual({ x: 100 - 500, y: 75 - 250 });
  const flungRight = clampOffset({ x: 2000, y: 2000 }, b, 0.5, 400, 300);
  expect(flungRight).toEqual({ x: 300, y: 225 });
});
