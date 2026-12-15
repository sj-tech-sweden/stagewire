// Dragging channel rows to a new number (issue #322), the rules without the DOM so they can be
// unit tested (web/e2e/unit/rowDrag.spec.ts). The component wiring is in
// src/composables/useRowDrag.js.
//
// Touch safety. A channel list is mostly scrolled on a phone, so a drag must never start from a
// scroll:
// - a drag only starts on the row's grip handle, never on the row itself;
// - with a finger or pen the handle has to be *held still* for `holdMs` first. Moving more than
//   `slop` px before that is a scroll or a swipe, and the gesture is dropped for good (it does not
//   arm later in the same touch);
// - with a mouse there is no scroll to confuse it with, so a small move (`mouseSlop`) starts it.

export const HOLD_MS = 350;
export const TOUCH_SLOP = 8;
export const MOUSE_SLOP = 4;

// The state of one press on a handle: 'pending' (waiting for the hold or the first move),
// 'armed' (dragging), or 'cancelled' (it was a scroll; ignore the rest of this press).
export function createHoldGate({ pointerType, x, y, t, holdMs = HOLD_MS, slop = TOUCH_SLOP, mouseSlop = MOUSE_SLOP }) {
  const mouse = pointerType === 'mouse';
  let state = 'pending';
  const far = (nx, ny, limit) => Math.hypot(nx - x, ny - y) > limit;
  return {
    get state() {
      return state;
    },
    // a finger that stayed put long enough arms the drag (the component calls this from a timer)
    tick(now) {
      if (state === 'pending' && !mouse && now - t >= holdMs) state = 'armed';
      return state;
    },
    move(nx, ny, now) {
      if (state !== 'pending') return state;
      if (mouse) {
        if (far(nx, ny, mouseSlop)) state = 'armed';
        return state;
      }
      if (now - t >= holdMs) state = 'armed';
      else if (far(nx, ny, slop)) state = 'cancelled';
      return state;
    },
  };
}

// Where a dragged channel goes when it is dropped on another row: it takes that row's number
// (the server shifts the rows in between, see api/app/domains/audio/channel_move.py). The marker
// is drawn on the side the channel will end up: below the row when it moves down the list, above
// when it moves up. Null when there is nothing to do.
export function dropTarget(fromNumber, overNumber) {
  const from = Number(fromNumber);
  const over = Number(overNumber);
  if (!(from >= 1) || !(over >= 1) || from === over) return null;
  return { to: over, side: over > from ? 'after' : 'before' };
}
