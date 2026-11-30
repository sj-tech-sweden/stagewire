import { defineStore } from 'pinia';
import { api } from '@/boot/api';

export const useSyncUtilitiesStore = defineStore('syncUtilities', {
  state: () => ({
    utilities: [],
    assignments: [],
    jobs: [],
    lists: [],
    loading: false,
    error: null,
    // The raw token is shown once after registration / regeneration and is never
    // stored in the browser beyond this in-memory field.
    oneTimeToken: null,
  }),
  actions: {
    async load() {
      this.loading = true;
      this.error = null;
      try {
        const [utilities, assignments] = await Promise.all([
          api.get('/sync/utilities'),
          api.get('/sync/assignments'),
        ]);
        this.utilities = utilities.data;
        this.assignments = assignments.data;
      } catch (err) {
        this.error = err.message || 'Failed to load sync utilities';
      } finally {
        this.loading = false;
      }
    },
    async loadJobs() {
      const { data } = await api.get('/jobs', { params: { newest_first: true, limit: 200 } });
      this.jobs = data;
    },
    async loadLists(jobId) {
      if (!jobId) {
        this.lists = [];
        return;
      }
      const { data } = await api.get(`/jobs/${jobId}/channel-lists`);
      this.lists = data;
    },
    async register(name) {
      const { data } = await api.post('/sync/utilities', { name });
      await this.load();
      this.oneTimeToken = data.token;
      return data;
    },
    async rename(utilityId, name) {
      await api.patch(`/sync/utilities/${utilityId}`, { name });
      await this.load();
    },
    async updateSettings(utilityId, payload) {
      const { data } = await api.patch(`/sync/utilities/${utilityId}/settings`, payload);
      const index = this.utilities.findIndex((utility) => utility.id === utilityId);
      if (index >= 0) this.utilities[index] = data;
      return data;
    },
    async clearStale(utilityId) {
      const { data } = await api.post(`/sync/utilities/${utilityId}/clear-stale`);
      return data;
    },
    async regenerate(utilityId) {
      const { data } = await api.post(`/sync/utilities/${utilityId}/token`);
      this.oneTimeToken = data.token;
    },
    async revoke(utilityId) {
      await api.delete(`/sync/utilities/${utilityId}`);
      this.utilities = this.utilities.filter((u) => u.id !== utilityId);
      this.assignments = this.assignments.filter((a) => a.utility_id !== utilityId);
      // Refetch so the authoritative connected flags come from the API.
      await this.load();
    },
    async push({ utilityId, jobId, listId }) {
      const { data } = await api.post('/sync/assignments', {
        utility_id: utilityId,
        job_id: jobId,
        list_id: listId,
      });
      await this.load();
      return data;
    },
    async unassign(assignmentId) {
      await api.delete(`/sync/assignments/${assignmentId}`);
      await this.load();
    },
    // WS events update only the affected row, so the UI reacts instantly without
    // refetching the whole registry on every status message.
    applyEvent(event) {
      const payload = event.payload || {};
      if (event.type === 'sync.presence') {
        const utility = this.utilities.find((u) => u.id === payload.utility_id);
        if (utility) {
          utility.connected = payload.connected;
          if (payload.platform) utility.platform = payload.platform;
          if (payload.version) utility.version = payload.version;
          if (payload.console_model) utility.console_model = payload.console_model;
        }
      } else if (event.type === 'sync.settings.status') {
        const utility = this.utilities.find((candidate) => candidate.id === payload.utility_id);
        if (utility) utility.settings_acked_revision = payload.revision;
      } else if (event.type === 'sync.status') {
        const assignment = this.assignments.find((a) => a.id === payload.assignment_id);
        if (assignment) {
          assignment.applied_revision = payload.applied_revision;
          assignment.last_error = payload.last_error || '';
        }
      } else if (event.type === 'sync.assignment' || event.type === 'sync.unassign') {
        // A push from another browser tab changes the registry; refresh it.
        this.load();
      }
    },
  },
});
