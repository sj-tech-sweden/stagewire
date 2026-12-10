import { test, expect } from '@playwright/test';
import { projectorShapes } from '../../src/utils/plotViews';

// #269 phase 4: a projection screen's picture height is its own vertical size (size_z_cm), not its
// plan depth (depth_cm, the thin strip it is drawn as).

const FITS = '#66BB6A';

function shapesFor(screen: Record<string, unknown>) {
  // a 1:1 throw, 4 m from a 4 m wide screen straight ahead
  const projector = { id: 'p', element_type: 'projector', position_x: 480, position_y: 600, width_cm: 40, depth_cm: 40, rotation: 0 };
  const elements = [{ id: 's', element_type: 'screen', position_x: 300, position_y: 190, width_cm: 400, depth_cm: 20, rotation: 0, ...screen }, projector];
  const deviceOf = () => ({ throw_ratio_min: 1, throw_ratio_max: 1, image_aspect_ratio: 16 / 9 });
  return JSON.stringify(projectorShapes({ elements, deviceOf, box: { w: 1000, h: 1000 } }));
}

test('the throw check uses the screen picture height from size_z_cm, not its plan depth', () => {
  // no picture height: the width limits the image, and 4 m fills a 4 m screen
  expect(shapesFor({ size_z_cm: null })).toContain(FITS);
  // a 1 m tall picture limits a 16:9 image to 1.78 m wide: 4 m is too far
  expect(shapesFor({ size_z_cm: 100 })).not.toContain(FITS);
});
