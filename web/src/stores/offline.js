import { defineStore } from 'pinia';
import * as db from '@/utils/offline/db';
import { keepReason } from '@/utils/offline/rules';

// Offline show-day reading (issue #380): whether the page is showing the saved copy, and the
// saved-jobs list. utils/offline/cache.js flips `active` when a GET is answered from the copy
// (or fails with no network); MainLayout and the crew share view show the banner and turn on
// view-only mode from it.
//
// Coming back: as soon as the network answers again (the browser's `online` event, or any request
// getting a real answer) the page reloads, so nothing on screen is left from the copy and nothing
// typed offline could be sent (writes are refused while offline; there is no queue).

let onlineListener = null;

function reloadPage() {
  window.location.reload();
}

export const useOfflineStore = defineStore('offline', {
  state: () => ({
    active: false,
    // per job: when the oldest answer shown from its copy was saved (ms), for the banner
    savedAt: {},
    // the saved jobs: [{jobId, title, eventDate, venueName, savedAt, openedAt, pinned, reason}]
    jobs: [],
    loaded: false,
    reloading: false,
  }),
  getters: {
    isPinned: (state) => (jobId) =>
      !!state.jobs.find((j) => j.jobId === String(jobId).toLowerCase())?.pinned,
  },
  actions: {
    // `served` is the saved answer just shown ({scope, savedAt}), or null
    goOffline(served) {
      this.active = true;
      if (served?.scope && served.savedAt) {
        const current = this.savedAt[served.scope];
        if (!current || served.savedAt < current) this.savedAt[served.scope] = served.savedAt;
      }
      if (!onlineListener && typeof window !== 'undefined') {
        onlineListener = () => this.backOnline();
        window.addEventListener('online', onlineListener);
      }
    },
    backOnline() {
      if (!this.active || this.reloading) return;
      this.reloading = true;
      // tests replace this to see the reload without one
      this.reload();
    },
    reload() {
      reloadPage();
    },
    touch(jobId, savedAt) {
      const job = this.jobs.find((j) => j.jobId === jobId);
      if (job) job.savedAt = savedAt;
    },
    async loadJobs() {
      if (!db.available()) {
        this.loaded = true;
        return;
      }
      try {
        const rows = await db.listJobs();
        const now = Date.now();
        // a row with no title yet is a job whose page never loaded: nothing to show for it
        this.jobs = rows
          .filter((r) => r.title)
          .map((r) => ({ ...r, reason: keepReason(r, now) }))
          .sort((a, b) => String(a.eventDate || '9999').localeCompare(String(b.eventDate || '9999')));
      } catch (err) {
        console.warn('[offline]', err);
      }
      this.loaded = true;
    },
    // "Keep offline": a pinned job is kept whatever its date, until it is unpinned.
    async setPinned(rawJobId, pinned) {
      if (!db.available()) return;
      const jobId = String(rawJobId).toLowerCase();
      const row = await db.updateJob(jobId, { pinned: !!pinned });
      const index = this.jobs.findIndex((j) => j.jobId === jobId);
      const entry = { ...row, reason: keepReason(row) };
      if (index >= 0) this.jobs.splice(index, 1, entry);
      else this.jobs.push(entry);
    },
    reset() {
      this.active = false;
      this.savedAt = {};
      this.jobs = [];
      this.loaded = false;
    },
  },
});
