import { defineStore } from 'pinia';
import { api } from '@/boot/api';

// One plan per channel list. The state is read through the authenticated GET only: the realtime
// `micplan.upsert` event carries ids, never plan data (the job room also reaches read-only crew
// sockets), so a co-editor's change arrives as "re-read list X".
const RELOAD_MS = 150;

export const useMicPlanStore = defineStore('micplan', {
  state: () => ({
    // listId -> plan read model (see api/app/domains/micplan/service.py read_state)
    plans: {},
    // listId -> a request is in flight (disables the buttons that would double-submit)
    busy: {},
    // listId -> last error text to show inline
    errors: {},
    // listId -> job id it was loaded for; a realtime event only reloads lists we hold
    jobs: {},
    timers: {},
  }),
  actions: {
    _path(jobId, listId) {
      return `/jobs/${jobId}/mic-plan/${listId}`;
    },
    async _run(jobId, listId, call) {
      this.busy[listId] = true;
      this.errors[listId] = '';
      try {
        const { data } = await call();
        return data;
      } catch (err) {
        this.errors[listId] = err?.response?.data?.detail || err.message || 'Request failed';
        throw err;
      } finally {
        this.busy[listId] = false;
      }
    },
    async load(jobId, listId) {
      this.jobs[listId] = jobId;
      const { data } = await api.get(this._path(jobId, listId));
      this.plans[listId] = data;
      return data;
    },
    async _mutate(jobId, listId, call) {
      const data = await this._run(jobId, listId, call);
      // Every mutating endpoint answers with the fresh read model.
      if (data && data.list_id) this.plans[listId] = data;
      return data;
    },
    saveConfig(jobId, listId, config) {
      return this._mutate(jobId, listId, () =>
        api.put(`${this._path(jobId, listId)}/config`, config),
      );
    },
    async fetchRundown(jobId, listId) {
      // 202 + request id; the rundown itself arrives over the Link socket and shows up through
      // the realtime event, so this only flags the fetch as pending.
      const data = await this._run(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/fetch`),
      );
      await this.load(jobId, listId);
      return data;
    },
    suggest(jobId, listId) {
      return this._mutate(jobId, listId, () => api.post(`${this._path(jobId, listId)}/suggest`));
    },
    accept(jobId, listId, proposalId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/accept`, { proposal_id: proposalId }),
      );
    },
    decline(jobId, listId, proposalId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/decline`, { proposal_id: proposalId }),
      );
    },
    retryWrite(jobId, listId) {
      return this._mutate(jobId, listId, () =>
        api.post(`${this._path(jobId, listId)}/retry-write`),
      );
    },
    // A co-editor (or Link) changed a plan: re-read it, coalescing a burst into one request.
    onRealtime(payload) {
      const listId = payload?.list_id;
      if (!listId || !this.jobs[listId]) return;
      clearTimeout(this.timers[listId]);
      this.timers[listId] = setTimeout(() => {
        this.load(this.jobs[listId], listId).catch(() => {});
      }, RELOAD_MS);
    },
  },
});
