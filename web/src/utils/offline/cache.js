// Offline show-day reading (issue #380): the engine that keeps a copy of the API answers a job's
// screens load, and serves that copy when the network is gone.
//
// How it works:
// - attachOfflineCache(instance) hooks an axios instance (the app's `api` and the crew share
//   view's `shareApi`). Every successful GET the app makes is stored in IndexedDB (db.js) under
//   the job whose page is open, keyed by path + sorted query (rules.requestKey). Nothing is
//   cached by the service worker: only app code writes here, and sign-out clears it.
// - A GET that fails with no answer at all (no network, DNS, a dropped connection) is answered
//   from the copy if there is one, and the app goes into offline mode (stores/offline.js): a
//   banner with the copy's time, and the view-only mode viewers get (utils/viewOnly.js).
// - Writes are never queued (Samuel: a wrong automation is worse than manual work). While offline
//   a write is refused at once, before it is sent, and nothing is replayed later.
// - When the device is back online (the `online` event, or any request answering again), the page
//   reloads, so everything on screen comes fresh from the server.
//
// Which jobs are kept is in rules.js (±10 days around the date, the last 5 opened, pinned).

import * as db from './db';
import { GLOBAL } from './db';
import { isJobItself, isKeptRequest, jobIdOfPath, jobsToKeep, requestKey, warmPaths } from './rules';
import { useOfflineStore } from '@/stores/offline';

// The newest answers outside any job (settings, connectors, /auth/me). They are small; this only
// stops the store growing without bound.
const GLOBAL_MAX = 300;
// A burst of live edits refreshes the copy once, this long after the last one.
const REFRESH_DEBOUNCE_MS = 10_000;
// Opening a job fetches its read screens in the background at most this often.
const WARM_AGAIN_AFTER_MS = 10 * 60_000;

export class OfflineError extends Error {
  constructor(message) {
    super(message);
    this.name = 'OfflineError';
    this.offline = true;
  }
}

function pageJobId() {
  return typeof window === 'undefined' ? null : jobIdOfPath(window.location.pathname);
}

function relativePath(config) {
  const url = String(config.url || '');
  const base = String(config.baseURL || '');
  if (base && url.startsWith(base)) return url.slice(base.length) || '/';
  return url;
}

function keyOf(config) {
  return requestKey(relativePath(config), config.params);
}

function isGet(config) {
  return String(config?.method || 'get').toLowerCase() === 'get';
}

// Only JSON-ish answers: downloads (exports, labels, PDFs) are blobs and are never kept.
function isStorable(config) {
  const type = config.responseType;
  return !type || type === 'json' || type === 'text';
}

function offlineStore() {
  try {
    return useOfflineStore();
  } catch {
    return null; // pinia not installed yet (a request during boot)
  }
}

function quietly(promise) {
  promise.catch((err) => console.warn('[offline]', err));
}

// --- the signed-in user -------------------------------------------------------------------------

// Saved data belongs to one user. When someone else signs in on this device, everything saved
// before is dropped before anything new is stored or served.
let ownerReady = Promise.resolve();
let ownerId = null;

export function noteUser(userId) {
  if (!db.available() || !userId || userId === ownerId) return ownerReady;
  ownerId = userId;
  ownerReady = (async () => {
    const saved = await db.getMeta('owner');
    if (saved !== userId) {
      await db.clearAll();
      await db.setMeta('owner', userId);
    }
  })();
  ownerReady.catch((err) => console.warn('[offline]', err));
  return ownerReady;
}

// Bumped by sign-out. A write that began before it (an answer already on its way, a background
// fetch) checks it right before touching IndexedDB, so nothing is put back after the clear.
let generation = 0;

// Sign-out: every saved job goes, including crew share-view copies on this device.
export async function clearOfflineData() {
  generation += 1;
  stopRecoveryProbe();
  ownerId = null;
  ownerReady = Promise.resolve();
  pendingRefresh.forEach((timer) => clearTimeout(timer));
  pendingRefresh.clear();
  const store = offlineStore();
  if (store) store.reset();
  if (!db.available()) return;
  try {
    await db.clearAll();
  } catch (err) {
    console.warn('[offline]', err);
  }
}

// --- recording ----------------------------------------------------------------------------------

async function describeJob(jobId, data, extra = {}) {
  if (!data || typeof data !== 'object') return;
  await db.updateJob(jobId, {
    title: data.title ?? null,
    eventDate: data.event_date ?? null,
    venueName: data.venue_name ?? null,
    ...extra,
  });
}

// The job an answer belongs to: the one its path names (a request for job A that lands after the
// user moved to job B is still A's), else the one it was fetched for, else the page's.
function scopeOf(config) {
  return jobIdOfPath(relativePath(config)) || config._offlineScope || pageJobId() || GLOBAL;
}

async function record(response, options, gen) {
  const { config, data } = response;
  const path = relativePath(config);
  if (!isKeptRequest(path)) return;
  await ownerReady;
  // signed out (or signed out and in again) since the answer was requested: drop it
  const current = () => gen === generation && options.canStore();
  if (!current()) return;
  const scope = scopeOf(config);
  const savedAt = Date.now();
  await db.putResponse(scope, keyOf(config), data, savedAt);
  if (scope === GLOBAL || !current()) return;
  const job = jobIdOfPath(path);
  if (job === scope && isJobItself(path)) await describeJob(scope, data, { appCopy: true });
  // the crew view gets its job inside /mobile-view
  if (job === scope && /\/mobile-view$/.test(path.split('?')[0])) {
    await describeJob(scope, data.job, { shareToken: config.params?.token ?? null });
  }
  if (!current()) return;
  await db.updateJob(scope, { savedAt });
  if (options.scope === 'app' && config._offlineBackground !== true) offlineStore()?.touch(scope, savedAt);
}

// --- serving ------------------------------------------------------------------------------------

async function lookup(config) {
  await ownerReady;
  const key = keyOf(config);
  const scope = jobIdOfPath(relativePath(config)) || pageJobId();
  return (
    (scope && (await db.getResponse(scope, key))) ||
    (await db.getResponse(GLOBAL, key)) ||
    (await db.getAnyResponse(key))
  );
}

function isNetworkFailure(error) {
  return !!error?.config && !error.response && error.code !== 'ERR_CANCELED' && !(error instanceof OfflineError);
}

// "No answer" is not always "no network": a server error the API sends without CORS headers (an
// unhandled 500) reaches the browser as the same bare network error. Before showing the copy,
// ask the API's liveness check: if it answers, the network is fine and the error is passed on as
// it was. The answer is reused for a few seconds, so a page of failing requests asks once.
const PROBE_REUSE_MS = 5_000;
const PROBE_TIMEOUT_MS = 4_000;
let probe = null;

// While the copy is shown, ask every so often whether the API answers again: when only the
// server was away (a restart, a deploy) the browser never fires `online`, and a screen that sends
// no request would otherwise stay read-only until a manual reload.
const RECOVERY_PROBE_MS = 15_000;
let recoveryTimer = null;

function startRecoveryProbe(baseURL) {
  if (recoveryTimer || typeof window === 'undefined') return;
  recoveryTimer = setInterval(async () => {
    probe = null;
    if (await probeOnline(baseURL)) {
      stopRecoveryProbe();
      offlineStore()?.backOnline();
    }
  }, RECOVERY_PROBE_MS);
}

function stopRecoveryProbe() {
  clearInterval(recoveryTimer);
  recoveryTimer = null;
}

async function probeOnline(baseURL) {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return false;
  if (probe && Date.now() - probe.at < PROBE_REUSE_MS) return probe.result;
  const at = Date.now();
  const result = (async () => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
    try {
      await fetch(`${String(baseURL || '').replace(/\/$/, '')}/health/live`, {
        cache: 'no-store',
        credentials: 'omit',
        signal: controller.signal,
      });
      return true;
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  })();
  probe = { at, result };
  return result;
}

// --- attaching ----------------------------------------------------------------------------------

// options.scope: 'app' (the signed-in app: only while signed in) or 'share' (the crew view).
// options.canStore(): false while nothing should be stored (signed out).
// options.offlineMessage(): the text of the error a refused write carries.
export function attachOfflineCache(instance, options = {}) {
  const opts = { scope: 'app', canStore: () => true, offlineMessage: () => 'Offline', ...options };
  if (!db.available()) return;

  instance.interceptors.request.use((config) => {
    const store = offlineStore();
    // signed out, the copy is never shown, so nothing is refused either (the sign-in itself)
    if (store?.active && opts.canStore() && !isGet(config)) throw new OfflineError(opts.offlineMessage());
    // only an answer to a request sent while offline proves the network is back; one that was
    // already on its way before the network went says nothing
    config._sentOffline = !!store?.active;
    return config;
  });

  instance.interceptors.response.use(
    (response) => {
      const { config } = response;
      const store = offlineStore();
      // An answer from the server while the page shows the copy: the network is back.
      if (store?.active && config._sentOffline && !response.fromOfflineCopy) store.backOnline();
      if (isGet(config) && config._offlineSkip !== true && isStorable(config) && opts.canStore()) {
        quietly(record(response, opts, generation));
      }
      return response;
    },
    async (error) => {
      // the crew view's link was revoked, expired or its job deleted: its copy goes too
      const status = error?.response?.status;
      if (opts.scope === 'share' && [401, 403, 404].includes(status) && error.config) {
        const job = jobIdOfPath(relativePath(error.config));
        if (job) quietly(db.deleteTokenKeys(job));
      }
      if (
        !isNetworkFailure(error) ||
        !isGet(error.config) ||
        error.config._offlineSkip === true ||
        !opts.canStore()
      ) {
        throw error;
      }
      if (await probeOnline(error.config.baseURL)) throw error;
      startRecoveryProbe(error.config.baseURL);
      const store = offlineStore();
      let saved = null;
      try {
        saved = await lookup(error.config);
      } catch (err) {
        console.warn('[offline]', err);
      }
      // the banner's time is the oldest job answer shown, per job (not /auth/me or settings)
      if (store) store.goOffline(saved && saved.scope !== GLOBAL && saved.key.startsWith('/jobs/') ? saved : null);
      if (!saved) throw error;
      return {
        data: saved.data,
        status: 200,
        statusText: 'OK',
        headers: {},
        config: error.config,
        request: null,
        fromOfflineCopy: true,
      };
    },
  );
}

// --- keeping the copy current -------------------------------------------------------------------

// Drop every saved job the rules no longer keep (and trim the global answers).
export async function prune(now = Date.now()) {
  if (!db.available()) return;
  const jobs = await db.listJobs();
  const keep = jobsToKeep(jobs, now);
  for (const job of jobs) if (!keep.has(job.jobId)) await db.deleteJob(job.jobId);
  await db.trimGlobal(GLOBAL_MAX);
}

// A job page opened: remember when (the "last 5 opened" rule), then prune.
export async function noteJobOpened(rawJobId) {
  // the same id as jobIdOfPath gives the answers (a typed URL may be upper case)
  const jobId = String(rawJobId || '').toLowerCase();
  if (!db.available() || !jobId) return;
  const gen = generation;
  await ownerReady;
  if (gen !== generation) return;
  await db.updateJob(jobId, { openedAt: Date.now() });
  await prune();
}

// Fetches each path in the background; resolves to how many got a real answer from the server.
async function fetchAll(api, jobId, paths, concurrency = 4) {
  const queue = [...paths];
  let fetched = 0;
  const worker = async () => {
    while (queue.length) {
      const path = queue.shift();
      try {
        const res = await api.get(path, { _offlineBackground: true, _offlineScope: jobId });
        if (!res.fromOfflineCopy) fetched += 1;
      } catch {
        /* a screen this job doesn't have (no venue, no list) or a hiccup: skip it */
      }
    }
  };
  await Promise.all(Array.from({ length: concurrency }, worker));
  return fetched;
}

// Opened online: fetch what the main read screens need, even the ones nobody opened, so the copy
// is complete for show day. Only for jobs the rules keep, so opening an old job costs nothing.
export async function warmJob(api, rawJobId) {
  const jobId = String(rawJobId || '').toLowerCase();
  if (!db.available() || !jobId || offlineStore()?.active) return;
  const gen = generation;
  await ownerReady;
  const row = await db.getJob(jobId);
  const keep = jobsToKeep(await db.listJobs());
  if (!row || !keep.has(jobId)) return;
  // reopening the job a few minutes later: the copy is still current (live edits refresh it)
  if (row.warmedAt && Date.now() - row.warmedAt < WARM_AGAIN_AFTER_MS) return;
  const started = Date.now();
  const [jobRes, listsRes] = await Promise.all([
    api.get(`/jobs/${jobId}`, { _offlineBackground: true, _offlineScope: jobId }),
    api.get(`/jobs/${jobId}/channel-lists`, { _offlineBackground: true, _offlineScope: jobId }),
  ]);
  // answered from the copy: the network went meanwhile, so this was no warm-up
  if (jobRes.fromOfflineCopy || listsRes.fromOfflineCopy) return;
  const lists = Array.isArray(listsRes.data) ? listsRes.data : [];
  const paths = warmPaths(jobRes.data, lists).slice(1);
  const fetched = await fetchAll(api, jobId, paths);
  // only a warm-up that (mostly) worked counts; otherwise the next opening tries again
  if (gen === generation && fetched >= paths.length / 2) await db.updateJob(jobId, { warmedAt: started });
}

const pendingRefresh = new Map();

// A live change arrived for an open job: once the burst settles, fetch every saved answer of the
// job again, so the copy follows edits made on other devices too (not only what this screen
// refetched on its own).
export function scheduleRefresh(api, rawJobId) {
  const jobId = String(rawJobId || '').toLowerCase();
  if (!db.available() || !jobId) return;
  clearTimeout(pendingRefresh.get(jobId));
  pendingRefresh.set(
    jobId,
    setTimeout(() => {
      pendingRefresh.delete(jobId);
      if (offlineStore()?.active) return;
      quietly(
        db.responseKeys(jobId).then((rows) => {
          const stale = Date.now() - REFRESH_DEBOUNCE_MS;
          return fetchAll(
            api,
            jobId,
            // never a crew-view answer (`?token=`): that link's token may have expired, and the
            // app's 401 handling would then sign the user out
            rows.filter((r) => r.savedAt < stale && !/[?&]token=/.test(r.key)).map((r) => r.key),
            2,
          );
        }),
      );
    }, REFRESH_DEBOUNCE_MS),
  );
}

export { db };
