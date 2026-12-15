// Drag a row by its grip handle and drop it on another row (issue #322, channel list). The rules
// (when a press becomes a drag, where a drop lands) are in src/utils/rowDrag.js; this is the
// browser side: pointer events, the drop marker and scrolling the list while dragging.
//
// How the rows are found. The handle carries `data-drag-handle="<row id>"`, so a row can be a
// table `<tr>` (the table component owns those) or a card marked `data-drag-row`: under the
// pointer we take the closest row element and read the id from the handle inside it. The marker
// is a class on that element (`row-drag-before` / `row-drag-after`, styled by the page), set
// directly because the `<tr>` is not ours to bind.
//
// Scrolling is never a drag: the handle needs a held finger before it arms (rowDrag.createHoldGate)
// and has `touch-action: none`, while the rest of the row scrolls as usual. A long press on the
// handle would otherwise open the browser's context menu, so the page prevents that on the handle.

import { onBeforeUnmount, ref } from 'vue';
import { scroll } from 'quasar';
import { HOLD_MS, createHoldGate, dropTarget } from '@/utils/rowDrag';

const EDGE_PX = 56; // how close to the top/bottom edge the pointer must be to scroll
const SCROLL_STEP = 14; // px per frame while it is there

export function useRowDrag({ numberOf, onDrop }) {
  const dragging = ref(null); // the id of the row being dragged, once armed
  let session = null;

  function rowAt(x, y) {
    const el = document.elementFromPoint(x, y);
    const row = el?.closest('[data-drag-row], tr');
    const id = row?.querySelector('[data-drag-handle]')?.dataset.dragHandle;
    return id ? { row, id } : null;
  }

  function mark(row, side) {
    if (session.marked && session.marked !== row) {
      session.marked.classList.remove('row-drag-before', 'row-drag-after');
    }
    session.marked = row;
    if (!row) return;
    row.classList.toggle('row-drag-before', side === 'before');
    row.classList.toggle('row-drag-after', side === 'after');
  }

  function track() {
    const hit = rowAt(session.x, session.y);
    const target = hit ? dropTarget(numberOf(session.id), numberOf(hit.id)) : null;
    session.target = target;
    mark(target ? hit.row : null, target?.side);
  }

  function arm() {
    session.source?.classList.add('row-drag-source');
    dragging.value = session.id;
    document.body.classList.add('row-dragging');
    navigator.vibrate?.(10); // a touch user feels the row being picked up
    const step = () => {
      if (!session || dragging.value === null) return;
      const box = session.scroller === window
        ? { top: 0, bottom: window.innerHeight }
        : session.scroller.getBoundingClientRect();
      const delta = session.y < box.top + EDGE_PX ? -SCROLL_STEP : session.y > box.bottom - EDGE_PX ? SCROLL_STEP : 0;
      if (delta) {
        const now = scroll.getVerticalScrollPosition(session.scroller);
        scroll.setVerticalScrollPosition(session.scroller, now + delta);
        track();
      }
      session.frame = requestAnimationFrame(step);
    };
    session.frame = requestAnimationFrame(step);
    track();
  }

  function finish(drop) {
    if (!session) return;
    const { id, target, timer, frame, source } = session;
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    mark(null);
    source?.classList.remove('row-drag-source');
    document.body.classList.remove('row-dragging');
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onCancel);
    window.removeEventListener('keydown', onKey);
    const armed = dragging.value !== null;
    session = null;
    dragging.value = null;
    if (drop && armed && target) onDrop(id, target.to);
  }

  function onMove(e) {
    if (!session || e.pointerId !== session.pointerId) return;
    session.x = e.clientX;
    session.y = e.clientY;
    if (dragging.value !== null) {
      e.preventDefault();
      track();
      return;
    }
    const state = session.gate.move(e.clientX, e.clientY, e.timeStamp);
    if (state === 'armed') arm();
    else if (state === 'cancelled') finish(false);
  }
  const onUp = (e) => e.pointerId === session?.pointerId && finish(true);
  const onCancel = (e) => e.pointerId === session?.pointerId && finish(false);
  const onKey = (e) => e.key === 'Escape' && finish(false);

  // @pointerdown on a row's handle
  function start(e, id) {
    if (session || (e.pointerType === 'mouse' && e.button !== 0)) return;
    if (e.pointerType === 'mouse') e.preventDefault(); // no text selection while dragging
    const handle = e.currentTarget;
    session = {
      id,
      pointerId: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      gate: createHoldGate({ pointerType: e.pointerType, x: e.clientX, y: e.clientY, t: e.timeStamp }),
      source: handle.closest('[data-drag-row], tr'),
      scroller: scroll.getScrollTarget(handle),
      target: null,
      marked: null,
    };
    if (e.pointerType !== 'mouse') {
      session.timer = setTimeout(() => {
        // a finger that has not moved by now arms the drag (a move would have cancelled it)
        if (session?.gate.tick(e.timeStamp + HOLD_MS) === 'armed') arm();
      }, HOLD_MS);
    }
    window.addEventListener('pointermove', onMove, { passive: false });
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onCancel);
    window.addEventListener('keydown', onKey);
  }

  onBeforeUnmount(() => finish(false));
  return { dragging, start };
}
