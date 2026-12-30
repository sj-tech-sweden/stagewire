import { defineStore } from 'pinia';
import { api } from '@/boot/api';

export const useSyncUtilitiesStore = defineStore('syncUtilities', {
  state: () => ({
    utilities: [],
    assignments: [],
    jobs: [],
    lists: [],
    videoAssignments: [],
    videoTelemetry: [],
    videoProposals: [],
    // Video devices belonging to jobs this utility is linked to. Populated on
    // demand for the setup form so unrelated job devices never appear.
    videoSetupDevices: [],
    // assignment id -> scopes (names, patch, ...) changed since the last send to that utility. Only
    // scopes the utility actually writes are ever listed (the server decides), so an entry means
    // pressing "Send to utility" would change something on the console.
    unsent: {},
    // What the user was already told about, so a toast appears when something new is unsent and not
    // again for every further edit of the same kind.
    unsentNotified: {},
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
        await this.loadVideo();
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
    async restart(utilityId) {
      const { data } = await api.post(`/sync/utilities/${utilityId}/restart`);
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
    // Issue #343: let the Link send mixer data for this list to the screens without a mic plan.
    async setMixerWithoutPlan(assignmentId, on) {
      const { data } = await api.patch(`/sync/assignments/${assignmentId}`, { mixer_without_plan: on });
      this.applyAssignment(data);
      return data;
    },
    // An assignment changed elsewhere (`sync.assignment.update` on the job socket) or by us.
    applyAssignment(assignment) {
      const index = this.assignments.findIndex((a) => a.id === assignment?.id);
      if (index >= 0) this.assignments[index] = { ...this.assignments[index], ...assignment };
    },
    async unassign(assignmentId) {
      await api.delete(`/sync/assignments/${assignmentId}`);
      await this.load();
    },
    // Re-read what has changed in a job since each utility last got its list. Returns the
    // assignments that gained unsent scopes this time (the caller toasts those); a send, or an edit
    // that is undone, empties the entry again.
    // ``quiet`` refreshes the indicators without using up the toast (the Link panel does this).
    async refreshUnsent(jobId, { quiet = false } = {}) {
      if (!jobId) return [];
      const { data } = await api.get('/sync/assignments/stale', { params: { job_id: jobId } });
      const unsent = { ...this.unsent };
      const notified = { ...this.unsentNotified };
      const fresh = [];
      for (const row of data) {
        if (!row.changed.length) {
          delete unsent[row.assignment_id];
          delete notified[row.assignment_id];
          continue;
        }
        unsent[row.assignment_id] = row.changed;
        if (quiet) continue;
        const seen = notified[row.assignment_id] || [];
        if (row.changed.some((scope) => !seen.includes(scope))) {
          fresh.push({ utilityId: row.utility_id, scopes: row.changed });
        }
        notified[row.assignment_id] = row.changed;
      }
      this.unsent = unsent;
      this.unsentNotified = notified;
      return fresh;
    },
    // Video sync is per job (all of that job's compound video devices). No stream
    // key ever comes back through these read endpoints: the API reports only a
    // `has_secret` flag and redacts telemetry/proposals.
    async loadVideo(jobId = null) {
      const options = jobId ? { params: { job_id: jobId } } : {};
      const [assignments, telemetry, proposals] = await Promise.all([
        api.get('/sync/video/assignments', options),
        api.get('/sync/video/telemetry', options),
        api.get('/sync/video/proposals', options),
      ]);
      this.videoAssignments = assignments.data;
      this.videoTelemetry = telemetry.data;
      this.videoProposals = proposals.data;
    },
    // Status is reported all the time and announced by no event, so an open page asks for it.
    async loadVideoTelemetry(jobId = null) {
      const options = jobId ? { params: { job_id: jobId } } : {};
      this.videoTelemetry = (await api.get('/sync/video/telemetry', options)).data;
    },
    async pushVideo({ utilityId, jobId }) {
      const { data } = await api.post('/sync/video/assignments', {
        utility_id: utilityId,
        job_id: jobId,
      });
      await this.loadVideo();
      return data;
    },
    async unassignVideo(assignmentId) {
      await api.delete(`/sync/video/assignments/${assignmentId}`);
      await this.loadVideo();
    },
    async loadVideoSetupDevices(utilityId) {
      const jobIds = [
        ...new Set(
          this.videoAssignments
            .filter((assignment) => assignment.utility_id === utilityId)
            .map((assignment) => assignment.job_id),
        ),
      ];
      const graphs = await Promise.all(jobIds.map((jobId) => api.get(`/jobs/${jobId}/graph`)));
      this.videoSetupDevices = graphs.flatMap((response, index) =>
        (response.data.devices || [])
          .filter(
            (device) =>
              device.domain === 'video' &&
              device.kind !== 'plot_element' &&
              !String(device.kind || '').startsWith('video_'),
          )
          .map((device) => ({
            label: `${device.name} · ${this.jobs.find((job) => job.id === jobIds[index])?.title || jobIds[index]}`,
            value: device.id,
            jobId: jobIds[index],
            host: device.attributes?.video?.atem_host || '',
            model: device.attributes?.video?.atem_model || '',
          })),
      );
      return this.videoSetupDevices;
    },
    async saveVideoDeviceSetup({ jobId, deviceId, atemHost, atemModel }) {
      const { data } = await api.patch(
        `/jobs/${jobId}/video/devices/${deviceId}/config`,
        { atem_host: atemHost || null, atem_model: atemModel || null },
      );
      return data;
    },
    async resolveVideoProposal(proposalId, approve) {
      const { data } = await api.post(`/sync/video/proposals/${proposalId}/${approve ? 'approve' : 'reject'}`);
      await this.loadVideo();
      return data;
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
          if ('outdated' in payload) utility.outdated = payload.outdated;
          if ('can_restart' in payload) utility.can_restart = payload.can_restart;
          if (payload.console_model) utility.console_model = payload.console_model;
          // The hello carries the full capabilities; prefer it so the protocol (fade gating) is
          // current. Fall back to merging only the console when an older API omitted it.
          if (payload.capabilities) utility.capabilities = payload.capabilities;
          else if (payload.console) utility.capabilities = { ...(utility.capabilities || {}), console: payload.console };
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
      } else if (event.type === 'video.status') {
        const assignment = this.videoAssignments.find((a) => a.id === payload.assignment_id);
        if (assignment) {
          assignment.applied_revision = payload.applied_revision;
          assignment.last_error = payload.last_error || '';
        }
      } else if (event.type === 'video.sync.proposal') {
        // A device reported a post-sync change. Refresh the prompt list; the
        // payload is only a fingerprint, never the proposed values.
        this.loadVideo();
      }
    },
  },
});
