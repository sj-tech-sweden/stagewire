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

// The box a scanned code names, when the code is a box label's QR (a crew-view link of this job,
// `…/jobs/<job>/view?token=…&device=<id>`); otherwise null, and the scan matches as before.
export function labelDeviceId(value, jobId) {
  let url;
  try {
    url = new URL(String(value || '').trim());
  } catch {
    return null;
  }
  if (!url.pathname.replace(/\/+$/, '').endsWith(`/jobs/${jobId}/view`)) return null;
  return url.searchParams.get('device') || null;
}

// --- Printing straight to a Brother QL (WebUSB), as stockwire-rental does --------------------

// The media descriptor for a continuous DK roll of `rollMm` (62 or 29), from the printer library's
// media table: the plain (black only) roll, never the two-colour one. Null when the table has none.
export function continuousMedia(rollMm, mediaTable) {
  return (
    Object.values(mediaTable || {}).find(
      (m) => m.type === 'continuous' && m.widthMm === rollMm && !m.palette && m.tapeSystem !== 'tze',
    ) || null
  );
}

// Where a label bitmap goes on a raster line of `dots` (the head's printable dots for the roll):
// centred, so a page as wide as the roll loses its unprintable edges evenly (they fall inside the
// label's margin, api labels.MARGIN_MM). Negative: the bitmap is wider and is cropped.
export const rasterOffset = (imageWidth, dots) => Math.round((dots - imageWidth) / 2);
