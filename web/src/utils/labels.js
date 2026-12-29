// What the labels dialog and the crew view's scanner need to know about box labels (issue #335). The
// labels themselves are designs (utils/labelEditor.js) drawn and printed in the browser.

// The devices a box label is picked for by default: those with more than one socket and something patched
// on them. A one-socket device (a mic, a DI) is listed too, for its own label, but a box label is for boxes.
// `items` are device label items (`sockets` is a list, `used` how many have a channel).
export const boxPicks = (items) =>
  new Set((items || []).filter((item) => item.used > 0 && item.sockets.length > 1).map((item) => item.id));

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
