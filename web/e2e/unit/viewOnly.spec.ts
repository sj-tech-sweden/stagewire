import { test, expect } from '@playwright/test';
import { blocksFocus, VIEW_ONLY_CLASS } from '../../src/utils/viewOnly';

// A minimal stand-in for DOM elements: what blocksFocus reads (matches, closest, classList).
function el(tag: string, viewOk = false) {
  return {
    matches: (sel: string) => sel.split(',').some((s) => s.trim().split(/[[\s]/)[0] === tag),
    closest: () => (viewOk ? {} : null),
  } as unknown as Element;
}
const body = (on: boolean) =>
  ({ classList: { contains: (c: string) => on && c === VIEW_ONLY_CLASS } }) as unknown as HTMLElement;

test('view-only mode lets go of an editable field unless it is marked view-ok', () => {
  expect(blocksFocus(el('input'), body(true))).toBe(true);
  expect(blocksFocus(el('textarea'), body(true))).toBe(true);
  expect(blocksFocus(el('input', true), body(true))).toBe(false); // a search box
  expect(blocksFocus(el('button'), body(true))).toBe(false); // tabs, menus, exports
  expect(blocksFocus(el('input'), body(false))).toBe(false); // editors and admins
  expect(blocksFocus(null as unknown as Element, body(true))).toBe(false);
});
