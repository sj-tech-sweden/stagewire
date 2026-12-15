import { defineStore } from 'pinia';
import { api } from '@/boot/api';

// The line-check checklist (issue #344), per channel list: which channels Stagewire Link has
// reported signal on since the check started. The server owns it (live state in Valkey, ended by
// itself after 2 hours); this store only mirrors it for the open job, from the REST answer and from
// `line_check.update` on the job socket, so every open tab ticks together (AGENTS.md section 11).
export const useLineCheckStore = defineStore('lineCheck', {
  state: () => ({
    // list id -> { list_id, running, started_at, ends_at, seen: { [number]: ms } }
    byList: {},
  }),
  actions: {
    async load(jobId, listId) {
      if (!jobId || !listId) return;
      const { data } = await api.get('/display/line-check', { params: { job_id: jobId, list_id: listId } });
      this.apply(data);
    },
    async start(jobId, listId) {
      const { data } = await api.post('/display/line-check', null, { params: { job_id: jobId, list_id: listId } });
      this.apply(data);
    },
    async end(jobId, listId) {
      const { data } = await api.delete('/display/line-check', { params: { job_id: jobId, list_id: listId } });
      this.apply(data);
    },
    // After the job socket reconnects: every check this tab shows, read again (ticks were missed).
    reload(jobId) {
      for (const listId of Object.keys(this.byList)) this.load(jobId, listId).catch(() => {});
    },
    apply(check) {
      if (!check?.list_id) return;
      this.byList = { ...this.byList, [check.list_id]: check };
    },
    clear() {
      this.byList = {};
    },
  },
});
