// The pure rules of offline show-day reading (issue #380), kept apart from IndexedDB and axios so
// e2e/unit/offlineRules.spec.ts can pin them.
//
// What is kept: every GET answer the app got while a job was open is stored under that job, and
// served again when the network is gone. Which jobs are kept (Samuel, in the issue): jobs whose
// date is within KEEP_DAYS days of today, the KEEP_RECENT jobs opened last, and any job someone
// marked "Keep offline". Everything else is dropped on the next prune.

export const KEEP_DAYS = 10;
export const KEEP_RECENT = 5;

const UUID = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}';
const JOB_PATH = new RegExp(`^/jobs/(${UUID})(?:/|$)`, 'i');
const JOB_ITSELF = new RegExp(`^/jobs/(${UUID})/?$`, 'i');

// The job a page (or an API path) belongs to: `/jobs/<id>`, `/jobs/<id>/view`, ... or null.
export function jobIdOfPath(path) {
  const match = JOB_PATH.exec(String(path || '').split('?')[0]);
  return match ? match[1].toLowerCase() : null;
}

// True for `GET /jobs/<id>` itself: its answer names the job (title, date) for the saved list.
export function isJobItself(path) {
  return JOB_ITSELF.test(String(path || '').split('?')[0]);
}

function encodeParams(params) {
  if (!params || typeof params !== 'object') return '';
  const pairs = [];
  for (const name of Object.keys(params).sort()) {
    const value = params[name];
    if (value === undefined || value === null) continue;
    const values = Array.isArray(value) ? value : [value];
    for (const v of values) pairs.push(`${encodeURIComponent(name)}=${encodeURIComponent(String(v))}`);
  }
  return pairs.join('&');
}

// One stable key per request: the path relative to the API base plus its query, with the query
// parameters sorted, whether they were written into the URL or passed as `params`.
export function requestKey(url, params) {
  const raw = String(url || '');
  const [path, query = ''] = raw.split('?');
  const merged = {};
  for (const part of query.split('&')) {
    if (!part) continue;
    const [name, value = ''] = part.split('=');
    const key = decodeURIComponent(name);
    const v = decodeURIComponent(value.replace(/\+/g, ' '));
    merged[key] = key in merged ? [].concat(merged[key], v) : v;
  }
  for (const [name, value] of Object.entries(params || {})) merged[name] = value;
  const encoded = encodeParams(merged);
  return encoded ? `${path}?${encoded}` : path;
}

// GETs never worth keeping: sign-in plumbing, the full jobs list (offline, the start page lists
// the saved jobs instead, so it never offers a job it can't open), live telemetry, and searches
// against outside systems.
const NOT_KEPT = [
  /^\/auth\/(?!me$)/,
  /^\/jobs\/?$/,
  /^\/stockwire\//,
  /^\/netbox\//,
  /\/telemetry$/,
  /\/history$/,
  /\/export(?:\/|$)/,
];

export function isKeptRequest(path) {
  const p = String(path || '').split('?')[0];
  return !NOT_KEPT.some((re) => re.test(p));
}

function dayNumber(value) {
  if (!value) return null;
  // event_date is a plain date (YYYY-MM-DD); read it as a calendar day, not a UTC instant
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  if (!m) return null;
  return Date.UTC(+m[1], +m[2] - 1, +m[3]) / 86_400_000;
}

function today(now) {
  const d = new Date(now);
  return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86_400_000;
}

// True when the job's date is within KEEP_DAYS days of today, either side.
export function isNearDate(eventDate, now = Date.now()) {
  const day = dayNumber(eventDate);
  if (day === null) return false;
  return Math.abs(day - today(now)) <= KEEP_DAYS;
}

// Which saved jobs to keep: [{jobId, eventDate, openedAt, pinned}] -> Set of job ids.
export function jobsToKeep(jobs, now = Date.now()) {
  const keep = new Set();
  for (const job of jobs) {
    if (job.pinned || isNearDate(job.eventDate, now)) keep.add(job.jobId);
  }
  const recent = [...jobs].sort((a, b) => (b.openedAt || 0) - (a.openedAt || 0)).slice(0, KEEP_RECENT);
  for (const job of recent) keep.add(job.jobId);
  return keep;
}

// Why a saved job is kept, for the saved-jobs list: 'pinned', 'date' or 'recent'.
export function keepReason(job, now = Date.now()) {
  if (job.pinned) return 'pinned';
  if (isNearDate(job.eventDate, now)) return 'date';
  return 'recent';
}

// The request paths a job's main read screens load (channel list, console/soft patch, mic plan,
// stage plot, power and rigging), fetched in the background when a job is opened online so the
// copy has them even for a screen nobody opened. Must match the screens' own GETs exactly
// (path and query), or the copy stores an answer no screen asks for. Captured from the app in
// Playwright; e2e/offline.spec.ts checks that the screens open offline from them.
export function warmPaths(job, lists = []) {
  const base = `/jobs/${job.id}`;
  const paths = [
    base,
    `${base}/graph`,
    `${base}/graph/effective`,
    `${base}/graph/validate`,
    `${base}/graph/power-load`,
    `${base}/graph/rigging/summary`,
    `${base}/channel-lists`,
    `${base}/power-outlets`,
    `${base}/fixture-types`,
    `${base}/console-presets`,
    `${base}/readiness`,
    '/auth/me',
    '/power-connectors',
    '/settings/company',
  ];
  if (job.venue_id) paths.push(`/venues/${job.venue_id}/power-outlets`);
  for (const list of lists) {
    const lb = `${base}/channel-lists/${list.id}`;
    paths.push(`${lb}/console`, `${lb}/soft-patch`, `${lb}/expansion`);
    paths.push(`${base}/mic-plan/${list.id}`, `${base}/graph/lists/${list.id}/shure-routing`);
  }
  return paths;
}

// "14:32" for a copy saved today, "21 Dec 14:32" for an older one (the banner and saved list).
export function formatSavedAt(savedAt, locale = 'en', now = Date.now()) {
  if (!savedAt) return '';
  const saved = new Date(savedAt);
  const time = saved.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  if (saved.toDateString() === new Date(now).toDateString()) return time;
  return `${saved.toLocaleDateString(locale, { day: 'numeric', month: 'short' })} ${time}`;
}
