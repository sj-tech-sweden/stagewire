import { defineStore } from 'pinia';
import { normalizeShureStatus } from '@/utils/shureStatus';

// Shure receiver telemetry is REALTIME ONLY (issue #198, phase 4): Link reports it on the job
// socket as `shure.status`, and nothing is persisted by that event. A freshly opened workspace
// therefore shows "waiting for Link" until the first report arrives (the freeshow store's
// pattern). An operator can explicitly snapshot a reading into attributes.shure.observed via
// POST .../shure-observed; that persisted copy is read from the graph device, not here.
export const useShureStatusStore = defineStore('shureStatus', {
  state: () => ({
    // job id (string) -> normalized { receivers, names, error, updatedAt }
    reports: {},
  }),
  getters: {
    forJob: (state) => (jobId) => state.reports[String(jobId)] || null,
  },
  actions: {
    apply(event, fallbackJobId = null) {
      if (event?.type !== 'shure.status') return;
      const payload = event.payload || {};
      const key = String(payload.job_id ?? fallbackJobId ?? '');
      if (!key) return;
      this.reports[key] = normalizeShureStatus(payload);
    },
    reset(jobId) {
      if (jobId == null) this.reports = {};
      else delete this.reports[String(jobId)];
    },
  },
});
