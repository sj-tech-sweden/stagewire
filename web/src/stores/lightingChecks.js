import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';

// The lamp check (#398): per job, each fixture marked OK or faulty with a note, and whether a
// faulty unit was sent to Stockwire. Editors mark; co-editors and viewers follow through the job
// room (`lighting.check.upsert` / `.delete` / `.reset`).
export const useLightingChecksStore = defineStore('lightingChecks', {
  state: () => ({
    // job id -> { fixture id -> check }
    byJob: {},
    // job id -> fixture id -> error text of this browser's last request for that fixture
    errors: {},
  }),
  getters: {
    checksFor: (state) => (jobId) => state.byJob[String(jobId)] || {},
    errorFor: (state) => (jobId, fixtureId) => state.errors[String(jobId)]?.[fixtureId] || '',
  },
  actions: {
    _put(jobId, row) {
      const key = String(jobId);
      this.byJob[key] = { ...(this.byJob[key] || {}), [row.fixture_id]: row };
    },
    _error(jobId, fixtureId, text) {
      const key = String(jobId);
      this.errors[key] = { ...(this.errors[key] || {}), [fixtureId]: text };
      return text;
    },
    async load(jobId) {
      const { data } = await api.get(`/jobs/${jobId}/lighting/checks`);
      this.byJob[String(jobId)] = Object.fromEntries((data || []).map((r) => [r.fixture_id, r]));
    },
    async mark(jobId, fixtureId, status, note) {
      this._error(jobId, fixtureId, '');
      try {
        const { data } = await api.put(`/jobs/${jobId}/lighting/checks/${fixtureId}`, { status, note: note ?? '' });
        this._put(jobId, data);
        return '';
      } catch (err) {
        return this._error(jobId, fixtureId, apiErrorText(err));
      }
    },
    async clear(jobId, fixtureId) {
      this._error(jobId, fixtureId, '');
      try {
        await api.delete(`/jobs/${jobId}/lighting/checks/${fixtureId}`);
        this.applyEvent({ type: 'lighting.check.delete', payload: { fixture_id: fixtureId } }, jobId);
        return '';
      } catch (err) {
        return this._error(jobId, fixtureId, apiErrorText(err));
      }
    },
    async reset(jobId) {
      await api.delete(`/jobs/${jobId}/lighting/checks`);
      this.byJob[String(jobId)] = {};
    },
    async sendToStockwire(jobId, fixtureId) {
      this._error(jobId, fixtureId, '');
      try {
        const { data } = await api.post(`/jobs/${jobId}/lighting/checks/${fixtureId}/stockwire`);
        this._put(jobId, data);
        return '';
      } catch (err) {
        return this._error(jobId, fixtureId, apiErrorText(err));
      }
    },
    applyEvent(event, jobId) {
      const key = String(jobId);
      if (event.type === 'lighting.check.upsert' && event.payload?.fixture_id) {
        this._put(key, event.payload);
      } else if (event.type === 'lighting.check.delete' && event.payload?.fixture_id) {
        const next = { ...(this.byJob[key] || {}) };
        delete next[event.payload.fixture_id];
        this.byJob[key] = next;
      } else if (event.type === 'lighting.check.reset') {
        this.byJob[key] = {};
      }
    },
  },
});
