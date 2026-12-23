import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { loadEnabledIntegrations } from '@/utils/integrations';

export const useStockwireStore = defineStore('stockwire', {
  state: () => ({
    categoryMap: {},
    gearTypes: [],
    categories: [],
    integration: { enabled: false, base_url: '', has_api_key: false },
    // Availability per job, keyed by jobId. Populated on demand by the availability panel
    // and reused inline by the device dialog so the Stockwire call happens once per job.
    jobAvailability: {},
  }),
  getters: {
    // Whether the stockwire-rental integration is enabled. Drives hiding of every
    // integration-dependent control across the app (see AGENTS.md: "when disabled, hide
    // all stockwire-connected UI"). The Settings stockwire tab stays visible so it can be re-enabled.
    isEnabled: (state) => !!state.integration.enabled,
  },
  actions: {
    async loadCategoryMap() {
      const { data } = await api.get('/settings/stockwire/category-map');
      this.categoryMap = data.mapping || {};
      this.gearTypes = data.gear_types || [];
    },
    async loadCategories() {
      const { data } = await api.get('/stockwire/categories');
      this.categories = data.categories || [];
    },
    categoryPath(id) {
      const found = this.categories.find((c) => c.id === id);
      return found ? found.path : '';
    },
    // Retries transient failures so a slow or dropped first request does not leave the integration
    // UI hidden for the whole session. If every attempt fails, the flags stay disabled (the safe
    // default) and the failure is logged instead of surfacing as an unhandled rejection.
    async loadIntegration() {
      try {
        const flags = await loadEnabledIntegrations();
        this.integration = { ...this.integration, enabled: !!flags.stockwire };
      } catch (error) {
        console.warn('Could not load the stockwire integration status', error);
      }
    },
    categoriesForGearType(gearType) {
      if (!gearType) return [];
      return Object.keys(this.categoryMap)
        .filter((cat) => this.categoryMap[cat] === gearType)
        .map(Number);
    },
    async searchProducts(params = {}) {
      const { data } = await api.get('/stockwire/products', { params });
      return data;
    },
    // Own equipment: products that have devices, with the device count as quantity.
    async searchOwnProducts(params = {}) {
      const { data } = await api.get('/stockwire/own-products', {
        params,
        paramsSerializer: { indexes: null },
      });
      return data;
    },
    // --- #293: venue links and rental-owned job fields (api stockwire/job_sync.py) ---
    // Copy what stockwire-rental owns onto a linked job; the job page calls this on open.
    // Returns { changed, venue_question }.
    async refreshJob(jobId) {
      const { data } = await api.post(`/stockwire/jobs/${jobId}/refresh`);
      return data;
    },
    // Is this Stagewire venue linked to a rental venue? Otherwise the same-name rental venues.
    async matchVenue(venueId) {
      const { data } = await api.get(`/stockwire/venues/${venueId}/match`);
      return data;
    },
    // Remember the rental venue for a Stagewire venue: { stockwire_venue_id } or { create: true }.
    async linkVenue(venueId, body) {
      const { data } = await api.put(`/stockwire/venues/${venueId}/link`, body);
      return data;
    },
    // Answer for a linked job whose rental venue is not linked yet: { venue_id } or { create: true }.
    async answerJobVenue(jobId, body) {
      const { data } = await api.post(`/stockwire/jobs/${jobId}/venue`, body);
      return data.job;
    },
    async searchRentalVenues(search) {
      const { data } = await api.get('/stockwire/rental-venues', { params: { search } });
      return data;
    },
    async jobVenueDetails(jobId) {
      const { data } = await api.get(`/stockwire/jobs/${jobId}/venue-details`);
      return data;
    },
    async venueLinks() {
      const { data } = await api.get('/stockwire/venue-links');
      return data;
    },
    async unlinkVenue(venueId) {
      await api.delete(`/stockwire/venue-links/${venueId}`);
    },
    async jobDeeplink(jobId) {
      const { data } = await api.get(`/stockwire/jobs/${jobId}/deeplink`);
      return data.url;
    },
    async getProduct(productId) {
      const { data } = await api.get(`/stockwire/products/${productId}`);
      return data;
    },
    async getProductDevices(productId) {
      const { data } = await api.get(`/stockwire/products/${productId}/devices`);
      return data.items || [];
    },
    // Minimum Stockwire stock per product across the job's date range vs what the job needs.
    async getJobAvailability(jobId) {
      const { data } = await api.get(`/stockwire/jobs/${jobId}/availability`);
      this.jobAvailability = { ...this.jobAvailability, [jobId]: data };
      return data;
    },
    // Fetch availability for a job only if we don't already have it, so inline and panel
    // views share one request.
    async ensureJobAvailability(jobId) {
      if (this.jobAvailability[jobId]) return this.jobAvailability[jobId];
      return this.getJobAvailability(jobId);
    },
  },
});
