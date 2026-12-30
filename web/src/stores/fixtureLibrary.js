import { defineStore } from 'pinia';
import { api } from '@/boot/api';

// A fixture type library is owned by exactly one context: a job or a venue. The same store serves
// both by switching the base path, so the venue Standard Base Rig reuses the job's library UI without
// duplicating it (see docs/history/venues-as-template-jobs.md, Phase 1).
const base = (ctx) =>
  ctx.kind === 'venue'
    ? `/venues/${ctx.id}/fixture-types`
    : `/jobs/${ctx.id}/fixture-types`;

export const useFixtureLibraryStore = defineStore('fixtureLibrary', {
  state: () => ({ ctx: null, types: [], loading: false }),
  actions: {
    async fetch(ctx) {
      if (!this.ctx || this.ctx.kind !== ctx.kind || this.ctx.id !== ctx.id) {
        this.types = [];
      }
      this.ctx = ctx;
      this.loading = true;
      try {
        const { data } = await api.get(base(ctx));
        this.types = data;
      } finally {
        this.loading = false;
      }
    },
    // A co-editor changed a type or mode (lighting.fixture_type.* / fixture_mode.*): load the
    // library again if it is the one shown, so the 3D view's live light and the library dialog
    // follow (the layouts live on the modes). Several events in a burst load it once.
    applyEvent(scope) {
      if (!this.ctx || this.ctx.kind !== scope.kind || String(this.ctx.id) !== String(scope.id)) return;
      clearTimeout(this._refresh);
      this._refresh = setTimeout(() => this.fetch(this.ctx).catch(() => {}), 150);
    },
    async createType(ctx, payload) {
      const { data } = await api.post(base(ctx), payload);
      await this.fetch(ctx);
      return data;
    },
    async updateType(ctx, typeId, payload) {
      await api.patch(`${base(ctx)}/${typeId}`, payload);
      await this.fetch(ctx);
    },
    async deleteType(ctx, typeId) {
      await api.delete(`${base(ctx)}/${typeId}`);
      await this.fetch(ctx);
    },
    async createMode(ctx, typeId, payload) {
      await api.post(`${base(ctx)}/${typeId}/modes`, payload);
      await this.fetch(ctx);
    },
    async updateMode(ctx, typeId, modeId, payload) {
      await api.patch(`${base(ctx)}/${typeId}/modes/${modeId}`, payload);
      await this.fetch(ctx);
    },
    async deleteMode(ctx, typeId, modeId) {
      await api.delete(`${base(ctx)}/${typeId}/modes/${modeId}`);
      await this.fetch(ctx);
    },
    async importFromStockwire(ctx, productId) {
      const { data } = await api.post(`${base(ctx)}/from-stockwire`, {
        product_id: String(productId),
      });
      await this.fetch(ctx);
      return data;
    },
    // Take one of the company's own fixtures (stores/ownFixtures.js) into this library, with all its
    // modes. A type of the same name gets its modes and 3D layouts.
    async useOwn(ctx, id) {
      const { data } = await api.post(`${base(ctx)}/from-own`, { id });
      await this.fetch(ctx);
      return data;
    },
    // Modes without a 3D layout get the one Stagewire knows for that very fixture and mode (own
    // fixtures, QLC+ library). Loads the library again only when something was filled.
    async fillKnownLayouts(ctx) {
      const { data } = await api.post(`${base(ctx)}/fill-known-layouts`);
      if (data.length) await this.fetch(ctx);
    },
    // The QLC+ fixture library bundled with the API (Apache-2.0): search it, then fill a type's 3D
    // layouts (strobe, colour and gobo wheels, pixel cells) and any missing modes from one fixture.
    async searchQlcplus(query) {
      const { data } = await api.get('/lighting/qlcplus-library', { params: { q: query } });
      return data;
    },
    // GDTF Share, with the organisation's own login (Settings): search, then fill a type from one
    // revision (by its rid).
    async searchGdtfShare(query) {
      const { data } = await api.get('/lighting/gdtf-share', { params: { q: query } });
      return data;
    },
    async fillFromGdtfShare(ctx, typeId, rid) {
      const { data } = await api.post(`${base(ctx)}/${typeId}/from-gdtf-share`, { rid });
      await this.fetch(ctx);
      return data;
    },
    async fillFromQlcplus(ctx, typeId, fixture) {
      const { data } = await api.post(`${base(ctx)}/${typeId}/from-qlcplus`, {
        manufacturer: fixture.manufacturer,
        model: fixture.model,
      });
      await this.fetch(ctx);
      return data;
    },
  },
});
