import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';

// The job's simple looks and DMX recordings for the 3D view (nothing is sent to the rig). Both are
// stored on the job so the whole crew sees them: editors save and delete, everyone follows through
// the job room (`lighting.look.upsert` / `.delete`, `lighting.recording.upsert` / `.delete`).
//
// A look is { id, name, position, data: { groups, focus } }; the 3D view works with the flat form
// { id, name, groups, focus } (utils/simpleLooks.js), so toLook / fromLook convert. A recording in
// the list carries no frames; play() fetches them.
export const toLook = (row) => ({ id: row.id, name: row.name, groups: row.data?.groups || {}, focus: row.data?.focus || {} });
const fromLook = (look) => ({ name: look.name, data: { groups: look.groups || {}, focus: look.focus || {} } });
const byPosition = (a, b) => (a.position ?? 0) - (b.position ?? 0) || String(a.name).localeCompare(String(b.name));

export const useLightingLooksStore = defineStore('lightingLooks', {
  state: () => ({
    // job id -> [look row]
    looks: {},
    // job id -> [recording meta]
    recordings: {},
    error: '',
  }),
  getters: {
    looksFor: (state) => (jobId) => (state.looks[String(jobId)] || []).map(toLook),
    recordingsFor: (state) => (jobId) => state.recordings[String(jobId)] || [],
  },
  actions: {
    async load(jobId) {
      const key = String(jobId);
      const [looks, recordings] = await Promise.all([
        api.get(`/jobs/${key}/lighting/looks`),
        api.get(`/jobs/${key}/lighting/recordings`),
      ]);
      this.looks[key] = looks.data || [];
      this.recordings[key] = recordings.data || [];
    },
    // Save a look (a new one gets a fresh id). Returns the saved look, or null with `error` set.
    async saveLook(jobId, look) {
      const id = look.id && !String(look.id).startsWith('saved-') && look.id !== 'custom' ? look.id : crypto.randomUUID();
      this.error = '';
      try {
        const { data } = await api.put(`/jobs/${jobId}/lighting/looks/${id}`, fromLook(look));
        this.applyEvent({ type: 'lighting.look.upsert', payload: data }, jobId);
        return toLook(data);
      } catch (err) {
        this.error = apiErrorText(err);
        return null;
      }
    },
    async deleteLook(jobId, id) {
      this.error = '';
      try {
        await api.delete(`/jobs/${jobId}/lighting/looks/${id}`);
        this.applyEvent({ type: 'lighting.look.delete', payload: { id } }, jobId);
      } catch (err) {
        this.error = apiErrorText(err);
      }
    },
    async saveRecording(jobId, name, frames) {
      this.error = '';
      try {
        const { data } = await api.post(`/jobs/${jobId}/lighting/recordings`, { name, frames });
        this.applyEvent({ type: 'lighting.recording.upsert', payload: data }, jobId);
        return data;
      } catch (err) {
        this.error = apiErrorText(err);
        return null;
      }
    },
    async fetchRecording(jobId, id) {
      const { data } = await api.get(`/jobs/${jobId}/lighting/recordings/${id}`);
      return data;
    },
    async deleteRecording(jobId, id) {
      this.error = '';
      try {
        await api.delete(`/jobs/${jobId}/lighting/recordings/${id}`);
        this.applyEvent({ type: 'lighting.recording.delete', payload: { id } }, jobId);
      } catch (err) {
        this.error = apiErrorText(err);
      }
    },
    applyEvent(event, jobId) {
      const key = String(jobId);
      const p = event.payload || {};
      if (!p.id) return;
      const list = event.type.startsWith('lighting.look.') ? 'looks' : 'recordings';
      const rows = (this[list][key] || []).filter((r) => r.id !== p.id);
      if (event.type.endsWith('.upsert')) rows.push(p);
      this[list][key] = list === 'looks' ? rows.sort(byPosition) : rows.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    },
  },
});
