// View-only mode for a viewer account (security review 2026-12-16; viewers are read-only across
// the app and the API refuses their writes). Samuel's call: the editors stay visible, with their
// fields shown but disabled, rather than hidden.
//
// Rather than threading a `readonly` prop through every editor (dozens of components and their
// dialogs), MainLayout puts VIEW_ONLY_CLASS on <body> while a viewer is signed in, and the rules
// in css/app.css grey out and ignore pointer input on every field, toggle, checkbox, slider,
// delete button, add button ([data-edit]) and dialog commit button, including dialogs, which
// Quasar teleports to <body>. Keyboard focus is the one thing CSS cannot stop, so the guard below
// blurs a text field that gets focus anyway (Tab).
//
// Controls that only change the *view* (search, filters, view/camera toggles, "Follow console",
// report and label options) carry the VIEW_OK_ATTR attribute and keep working, and so does
// everything inside an element that has it.
//
// The crew share view and the screens live outside MainLayout, so they never get the class.

export const VIEW_ONLY_CLASS = 'sw-view-only';
export const VIEW_OK_ATTR = 'data-view-ok';

const EDITABLE = 'input, textarea, select, [contenteditable=""], [contenteditable="true"]';

// Exported for the unit test: should focus on this element be refused in view-only mode?
export function blocksFocus(element, body = document.body) {
  if (!body.classList.contains(VIEW_ONLY_CLASS)) return false;
  if (!element || typeof element.matches !== 'function' || !element.matches(EDITABLE)) return false;
  return !element.closest(`[${VIEW_OK_ATTR}]`);
}

function onFocusIn(event) {
  if (blocksFocus(event.target)) event.target.blur();
}

// Turn view-only mode on or off. Idempotent; MainLayout calls it whenever the role may change.
export function setViewOnly(on, doc = document) {
  doc.body.classList.toggle(VIEW_ONLY_CLASS, !!on);
  if (on) doc.addEventListener('focusin', onFocusIn, true);
  else doc.removeEventListener('focusin', onFocusIn, true);
}
