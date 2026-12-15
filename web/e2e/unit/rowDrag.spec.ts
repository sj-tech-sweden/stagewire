import { test, expect } from '@playwright/test';
import { HOLD_MS, createHoldGate, dropTarget } from '../../src/utils/rowDrag';

// Issue #322: dragging a channel row must never start from a scroll on a touch screen. One test
// walks the press rules (finger: hold still first, a move before that is a scroll and stays
// dropped; mouse: a small move starts it), the other where a drop lands.
test('a finger must hold the handle still before a drag starts; a mouse starts on a small move', () => {
  const press = (pointerType: string) => createHoldGate({ pointerType, x: 100, y: 100, t: 0 });

  // a swipe that starts on the handle is a scroll: cancelled, and it does not arm later
  const swipe = press('touch');
  expect(swipe.move(100, 120, 50)).toBe('cancelled');
  expect(swipe.tick(HOLD_MS + 10)).toBe('cancelled');
  expect(swipe.move(100, 300, HOLD_MS + 20)).toBe('cancelled');

  // a jitter of a few px while holding is still a hold
  const hold = press('touch');
  expect(hold.move(103, 104, 100)).toBe('pending');
  expect(hold.tick(HOLD_MS - 1)).toBe('pending');
  expect(hold.tick(HOLD_MS)).toBe('armed');
  expect(hold.move(100, 400, HOLD_MS + 50)).toBe('armed');

  // a pen behaves like a finger
  expect(press('pen').move(100, 130, 20)).toBe('cancelled');

  // a mouse has nothing to scroll by dragging: a small move starts it, time alone does not
  const mouse = press('mouse');
  expect(mouse.tick(5000)).toBe('pending');
  expect(mouse.move(102, 101, 10)).toBe('pending');
  expect(mouse.move(100, 110, 20)).toBe('armed');
});

test('a dropped channel takes the number of the row it is dropped on', () => {
  expect(dropTarget(3, 7)).toEqual({ to: 7, side: 'after' }); // down the list: marker below
  expect(dropTarget(7, 3)).toEqual({ to: 3, side: 'before' }); // up the list: marker above
  expect(dropTarget(4, 4)).toBeNull(); // onto itself
  expect(dropTarget(0, 4)).toBeNull(); // an unnumbered channel has no place to move from
  expect(dropTarget(4, undefined)).toBeNull();
});
