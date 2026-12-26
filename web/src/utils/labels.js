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

// Those choices for a select. A never-expiring link is for editors only, as in the Share dialog (the
// API refuses it too).
export const lifetimeOptions = (canEdit, t) =>
  LINK_LIFETIMES.filter((value) => value !== 0 || canEdit).map((value) => {
    if (value === null) return { value, label: t('labels.lifetimeDefault') };
    if (value === 0) return { value, label: t('labels.lifetimeNever') };
    return { value, label: t('labels.lifetimeDays', { count: value / 1440 }, value / 1440) };
  });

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
