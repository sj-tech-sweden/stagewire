import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { shureModelOptions, shureBandOptions } from '@/utils/shureReceiverPresets';

// Two independent global Shure receiver preset catalogs (issue #198): models (name +
// channel count + Dante/encryption defaults) and RF bands (just the code). Built-ins ship
// in utils/shureReceiverPresets.js; `models`/`bands` hold the operator-added DB rows.
// Fetched when the Add-receiver dialog opens; job-room realtime events (with a `kind`
// discriminator) keep two people editing the SAME job in sync (AGENTS.md §11).

export const useShureReceiverPresetsStore = defineStore('shureReceiverPresets', {
  state: () => ({
    models: [],
    bands: [],
  }),
  getters: {
    modelOptions: (state) => shureModelOptions(state.models),
    bandOptions: (state) => shureBandOptions(state.bands),
  },
  actions: {
    async load() {
      const [{ data: models }, { data: bands }] = await Promise.all([
        api.get('/shure/receiver-models'),
        api.get('/shure/rf-bands'),
      ]);
      this.models = models;
      this.bands = bands;
    },
    async addModel(model, jobId) {
      const { data } = await api.post('/shure/receiver-models', model, {
        params: jobId ? { job_id: jobId } : {},
      });
      const idx = this.models.findIndex((row) => row.id === data.id);
      if (idx >= 0) this.models.splice(idx, 1, data);
      else this.models.push(data);
      return data;
    },
    async addBand(code, jobId) {
      const { data } = await api.post('/shure/rf-bands', { code }, {
        params: jobId ? { job_id: jobId } : {},
      });
      const idx = this.bands.findIndex((row) => row.id === data.id);
      if (idx >= 0) this.bands.splice(idx, 1, data);
      else this.bands.push(data);
      return data;
    },
    async removeModel(id, jobId) {
      await api.delete(`/shure/receiver-models/${id}`, {
        params: jobId ? { job_id: jobId } : {},
      });
      this.models = this.models.filter((row) => row.id !== id);
    },
    async removeBand(id, jobId) {
      await api.delete(`/shure/rf-bands/${id}`, {
        params: jobId ? { job_id: jobId } : {},
      });
      this.bands = this.bands.filter((row) => row.id !== id);
    },
    applyEvent(event) {
      const row = event.payload || {};
      const list = row.kind === 'band' ? this.bands : this.models;
      if (event.type === 'shure.preset.upsert') {
        const idx = list.findIndex((item) => item.id === row.id);
        if (idx >= 0) list.splice(idx, 1, { ...row });
        else list.push({ ...row });
      } else if (event.type === 'shure.preset.delete') {
        if (row.kind === 'band') this.bands = this.bands.filter((item) => item.id !== row.id);
        else this.models = this.models.filter((item) => item.id !== row.id);
      }
    },
  },
});
