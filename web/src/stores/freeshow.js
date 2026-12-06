import { defineStore } from 'pinia';

// FreeShow readiness is REALTIME ONLY (issue #195): the Link utility reports it on the job socket
// (`freeshow.readiness`) and on the observer socket (`freeshow.status`). Nothing is persisted and
// there is no REST endpoint, so a freshly opened page has no data and shows "waiting for Link"
// until the first report arrives. Never poll or refetch this state.
export const useFreeshowStore = defineStore('freeshow', {
  state: () => ({
    // job id (string) -> full readiness report: reachable, shows, outputs, warnings, error, ...
    readiness: {},
    // utility id (string) -> compact health for the Link utilities page badge
    utilityStatus: {},
  }),
  getters: {
    readinessFor: (state) => (jobId) => state.readiness[String(jobId)] || null,
    utilityStatusFor: (state) => (utilityId) => state.utilityStatus[String(utilityId)] || null,
  },
  actions: {
    // Route the two FreeShow events into the right map. Both carry `utility_id`, so a readiness
    // report also keeps the compact badge current when this browser only saw the job-room event.
    apply(event) {
      const payload = event?.payload || {};
      if (event?.type === 'freeshow.readiness') {
        const jobId = payload.job_id ?? event.job_id;
        if (jobId == null) return;
        this.readiness[String(jobId)] = payload;
        this.setUtilityStatus(payload.utility_id ?? event.utility_id, payload);
      } else if (event?.type === 'freeshow.status') {
        this.setUtilityStatus(payload.utility_id ?? event.utility_id, payload);
      }
    },
    // Compact health: reachable + warning count. `warnings` is the full list on a job-room
    // readiness report but a `warning_count` integer on the observer event, so normalise both.
    setUtilityStatus(utilityId, payload) {
      if (utilityId == null) return;
      const warnings = Array.isArray(payload.warnings)
        ? payload.warnings.length
        : Number(payload.warning_count ?? payload.warnings ?? 0) || 0;
      this.utilityStatus[String(utilityId)] = {
        reachable: Boolean(payload.reachable),
        warnings,
        updated_at: payload.updated_at ?? null,
      };
    },
    // Called when a component leaves a job scope: with no id, forget every report.
    reset(jobId) {
      if (jobId == null) this.readiness = {};
      else delete this.readiness[String(jobId)];
    },
  },
});
