// Stagebox labels (issue #335): the dialog's choice of boxes. The labels themselves are drawn on
// the server (api/app/domains/reports/labels.py).

// Boxes with a used socket first, then by name. A one-socket device (a mic, a DI) is listed too,
// for its cable label, but is not picked by default: a box label is for multi-socket boxes.
export const sortBoxes = (boxes) =>
  [...(boxes || [])].sort(
    (a, b) => Number(b.used > 0) - Number(a.used > 0) || String(a.name).localeCompare(String(b.name)),
  );

export const defaultPicks = (boxes) =>
  new Set((boxes || []).filter((b) => b.used > 0 && b.sockets > 1).map((b) => b.id));

// The QR link's lifetime choices, in minutes as POST /jobs/{id}/share takes them; null is the
// server's default, 0 a link that never expires.
export const LINK_LIFETIMES = [null, 60 * 24, 60 * 24 * 7, 60 * 24 * 30, 0];
