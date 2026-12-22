// The IndexedDB side of offline show-day reading (issue #380): a small promise wrapper around one
// database. Only app code writes here; the service worker never caches API answers (a cached
// answer there would outlive sign-out, and it could not tell which user it belongs to).
//
// Stores:
// - responses: one GET answer per (scope, request key). The scope is the job the answer was
//   fetched for (the page's job), or GLOBAL for answers fetched outside a job page.
// - jobs: one row per saved job: title, date, when it was saved and opened, and the
//   "Keep offline" pin. The saved-jobs list and the prune read it.
// - meta: small values, e.g. which user the saved data belongs to.

const DB_NAME = 'stagewire-offline';
const DB_VERSION = 1;
export const GLOBAL = '_';

let dbPromise = null;

function promisify(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function done(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('IndexedDB transaction aborted'));
  });
}

export function available() {
  return typeof indexedDB !== 'undefined';
}

function open() {
  if (!available()) return Promise.reject(new Error('IndexedDB is not available'));
  if (!dbPromise) {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      const responses = db.createObjectStore('responses', { keyPath: 'id' });
      responses.createIndex('scope', 'scope');
      responses.createIndex('key', 'key');
      db.createObjectStore('jobs', { keyPath: 'jobId' });
      db.createObjectStore('meta', { keyPath: 'name' });
    };
    dbPromise = promisify(request).then((db) => {
      // another tab upgrading or deleting the database: let it, and reopen on next use
      db.onversionchange = () => {
        db.close();
        dbPromise = null;
      };
      return db;
    });
    dbPromise.catch(() => {
      dbPromise = null;
    });
  }
  return dbPromise;
}

async function store(name, mode = 'readonly') {
  const db = await open();
  const tx = db.transaction(name, mode);
  return { tx, store: tx.objectStore(name) };
}

export async function putResponse(scope, key, data, savedAt = Date.now()) {
  const { tx, store: s } = await store('responses', 'readwrite');
  s.put({ id: `${scope}|${key}`, scope, key, data, savedAt });
  await done(tx);
}

export async function getResponse(scope, key) {
  const { store: s } = await store('responses');
  return (await promisify(s.get(`${scope}|${key}`))) || null;
}

// The newest copy of this request under any scope (e.g. /auth/me fetched on another job's page).
export async function getAnyResponse(key) {
  const { store: s } = await store('responses');
  const rows = await promisify(s.index('key').getAll(key));
  return rows.sort((a, b) => b.savedAt - a.savedAt)[0] || null;
}

export async function responseKeys(scope) {
  const { store: s } = await store('responses');
  const rows = await promisify(s.index('scope').getAll(scope));
  return rows.map((r) => ({ key: r.key, savedAt: r.savedAt }));
}

// The crew-view answers of a job (their key carries the link's `token=`), for a revoked link.
export async function deleteTokenKeys(scope) {
  const { tx, store: s } = await store('responses', 'readwrite');
  const rows = await promisify(s.index('scope').getAll(scope));
  for (const row of rows) if (/[?&]token=/.test(row.key)) s.delete(row.id);
  await done(tx);
}

export async function deleteScope(scope) {
  const { tx, store: s } = await store('responses', 'readwrite');
  const ids = await promisify(s.index('scope').getAllKeys(scope));
  for (const id of ids) s.delete(id);
  await done(tx);
}

// Keep the newest `max` global answers (they are small, but nothing else bounds them).
export async function trimGlobal(max) {
  const { tx, store: s } = await store('responses', 'readwrite');
  const rows = await promisify(s.index('scope').getAll(GLOBAL));
  rows.sort((a, b) => b.savedAt - a.savedAt);
  for (const row of rows.slice(max)) s.delete(row.id);
  await done(tx);
}

export async function getJob(jobId) {
  const { store: s } = await store('jobs');
  return (await promisify(s.get(jobId))) || null;
}

export async function listJobs() {
  const { store: s } = await store('jobs');
  return promisify(s.getAll());
}

// Merge `patch` into the job's row (creating it), so a pin is not lost when the title updates.
export async function updateJob(jobId, patch) {
  const { tx, store: s } = await store('jobs', 'readwrite');
  const current = (await promisify(s.get(jobId))) || { jobId, pinned: false };
  const next = { ...current, ...patch, jobId };
  s.put(next);
  await done(tx);
  return next;
}

export async function deleteJob(jobId) {
  const { tx, store: s } = await store('jobs', 'readwrite');
  s.delete(jobId);
  await done(tx);
  await deleteScope(jobId);
}

export async function getMeta(name) {
  const { store: s } = await store('meta');
  return (await promisify(s.get(name)))?.value ?? null;
}

export async function setMeta(name, value) {
  const { tx, store: s } = await store('meta', 'readwrite');
  s.put({ name, value });
  await done(tx);
}

// Everything, for sign-out and a change of user.
export async function clearAll() {
  if (!available()) return;
  const db = await open();
  const tx = db.transaction(['responses', 'jobs', 'meta'], 'readwrite');
  for (const name of ['responses', 'jobs', 'meta']) tx.objectStore(name).clear();
  await done(tx);
}
