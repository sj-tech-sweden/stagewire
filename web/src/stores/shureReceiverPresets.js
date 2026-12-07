import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { shurePresetOptions } from '@/utils/shureReceiverPresets';

// Global Shure receiver model / RF-band presets (issue #198, phase 2). Built-ins ship in
// utils/shureReceiverPresets.js; `custom` holds the operator-added DB rows. The catalog is
// shared by every job, so it is fetched when the Add-receiver dialog opens (the same
// re-fetch-on-open precedent as the report templates), and job-room realtime events keep
// two people editing the SAME job in sync without a manual refresh (AGENTS.md §11).
export const useShureReceiverPresetsStore = defineStore('shureReceiverPresets', {
  state: () => ({
    custom: [],
  }),
  getters: {
    options: (state) => shurePresetOptions(state.custom),
  },
  actions: {
    async load() {
      const { data } = await api.get('/shure/receiver-presets');
      this.custom = data;
    },
    async add(preset, jobId) {
      const { data } = await api.post('/shure/receiver-presets', preset, {
        params: jobId ? { job_id: jobId } : {},
      });
      // Idempotent on the server: a repeated (model, band) returns the existing row.
      const idx = this.custom.findIndex((row) => row.id === data.id);
      if (idx >= 0) this.custom.splice(idx, 1, data);
      else this.custom.push(data);
      return data;
    },
    async remove(id, jobId) {
      await api.delete(`/shure/receiver-presets/${id}`, {
        params: jobId ? { job_id: jobId } : {},
      });
      this.custom = this.custom.filter((row) => row.id !== id);
    },
    // Applied by the job workspace's socket handler. Other jobs re-fetch on dialog open.
    applyEvent(event) {
      const row = event.payload || {};
      if (event.type === 'shure.preset.upsert') {
        const idx = this.custom.findIndex((item) => item.id === row.id);
        if (idx >= 0) this.custom.splice(idx, 1, { ...row });
        else this.custom.push({ ...row });
      } else if (event.type === 'shure.preset.delete') {
        this.custom = this.custom.filter((item) => item.id !== row.id);
      }
    },
  },
});
