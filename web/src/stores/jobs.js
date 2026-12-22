import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { applyJobListEvent } from '@/utils/jobList';

export const PAGE_SIZE = 50;

export const useJobsStore = defineStore('jobs', {
  state: () => ({
    jobs: [],
    total: 0,
    search: '',
    loading: false,
    error: null,
  }),
  getters: {
    hasMore: (state) => state.jobs.length < state.total,
  },
  actions: {
    // The newest jobs first, a page at a time; `search` filters on title, venue and Stockwire id on
    // the server, so the list stays quick with thousands of jobs.
    async fetchJobs({ search = this.search, more = false } = {}) {
      this.loading = true;
      this.error = null;
      try {
        const { data, headers } = await api.get('/jobs', {
          params: {
            search: search || undefined,
            newest_first: true,
            skip: more ? this.jobs.length : 0,
            limit: PAGE_SIZE,
          },
        });
        this.search = search;
        // a job made live since the last page (job.create) moved the server's pages down by one,
        // so the next page can repeat a row already shown
        const shown = new Set(this.jobs.map((j) => j.id));
        this.jobs = more ? [...this.jobs, ...data.filter((j) => !shown.has(j.id))] : data;
        this.total = Number(headers['x-total-count'] ?? this.jobs.length);
      } catch (err) {
        this.error = err.message || 'Failed to load jobs';
      } finally {
        this.loading = false;
      }
    },
    loadMore() {
      return this.fetchJobs({ more: true });
    },
    // Live job list (#381): utils/jobList.js
    applyEvent(event) {
      applyJobListEvent(this, event);
    },
    async createJob(payload) {
      const { data } = await api.post('/jobs', payload);
      return data;
    },
  },
});
