import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { subscribeInstance } from '@/utils/instanceSocket';

// The label designs that users saved, for every job (`/label-designs`). Realtime: like the channel templates they
// belong to no job, so a save in another browser arrives in the company-wide room (utils/instanceSocket.js). The
// page that shows them calls `open` and, when it is left, what `open` gives.
export const useLabelDesignsStore = defineStore('labelDesigns', {
  state: () => ({ items: [] }),
  actions: {
    async load() {
      this.items = (await api.get('/label-designs')).data;
    },
    open() {
      return subscribeInstance({
        onEvent: (event) => {
          if (event?.type === 'label_designs.update') this.items = event.payload.designs;
        },
        onReconnect: () => this.load().catch(() => {}), // what was missed comes with the next event
      });
    },
    // A new design, or with an id a change of that one
    async save({ id, ...body }) {
      const { data } = await (id ? api.put(`/label-designs/${id}`, body) : api.post('/label-designs', body));
      this.items = [...this.items.filter((item) => item.id !== data.id), data].sort((a, b) =>
        a.name.localeCompare(b.name),
      );
      return data;
    },
    async remove(id) {
      await api.delete(`/label-designs/${id}`);
      this.items = this.items.filter((item) => item.id !== id);
    },
  },
});
