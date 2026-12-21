import { defineStore } from 'pinia';
import { api } from '@/boot/api';

// The job's "Ready for show" findings (issue #379). The server works them out from the same rules
// the editors use (GET /jobs/:id/readiness); this store only holds the answer for the open job.
//
// It is refreshed, debounced, whenever the job's data changes on the job socket (AGENTS.md
// section 11): any graph / list / channel / device / fixture / power and rigging / Stockwire / video
// event, an undo,
// and the page's own `readiness.*` events (an acknowledgement, a new console check). Several edits
// in a row cost one read.
export const REFRESH_EVENTS = /^(graph\.|job\.update|list\.|channel\.|device\.|lighting\.fixture\.|rigging\.|stockwire\.|video\.|readiness\.|history\.restore)/;
const REFRESH_DELAY_MS = 1500;

let timer = null;

export const useReadinessStore = defineStore('readiness', {
  state: () => ({
    jobId: null,
    findings: [],
    checks: [],
    consoleCheck: null,
    loaded: false,
    loading: false,
    error: null,
  }),
  getters: {
    // what the tab's badge counts: what still needs someone (acknowledged warnings do not)
    openCount: (state) => state.findings.filter((f) => !f.ack).length,
    blockerCount: (state) => state.findings.filter((f) => f.severity === 'blocker').length,
  },
  actions: {
    apply(data) {
      this.findings = data?.findings || [];
      this.checks = data?.checks || [];
      this.consoleCheck = data?.console_check || null;
      this.loaded = true;
      this.error = null;
    },
    async load(jobId) {
      if (!jobId) return;
      if (jobId !== this.jobId) {
        this.$reset();
        this.jobId = jobId;
      }
      this.loading = true;
      try {
        const { data } = await api.get(`/jobs/${jobId}/readiness`);
        if (jobId === this.jobId) this.apply(data);
      } catch (err) {
        if (jobId === this.jobId) this.error = err;
      } finally {
        this.loading = false;
      }
    },
    scheduleRefresh(delay = REFRESH_DELAY_MS) {
      if (!this.jobId) return;
      clearTimeout(timer);
      const jobId = this.jobId;
      timer = setTimeout(() => this.load(jobId), delay);
    },
    async acknowledge(finding, acknowledged) {
      const url = `/jobs/${this.jobId}/readiness/acks`;
      const { data } = acknowledged
        ? await api.post(url, { key: finding.key })
        : await api.delete(url, { params: { key: finding.key } });
      this.apply(data);
    },
    clear() {
      clearTimeout(timer);
      this.$reset();
    },
  },
});
