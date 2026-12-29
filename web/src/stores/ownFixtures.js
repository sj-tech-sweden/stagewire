import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { ensureInstanceSocket, subscribeInstance } from '@/utils/instanceSocket';

// The company's own fixtures (api/app/domains/lighting/own_fixtures.py): fixtures that no library
// has, sent here from Stagewire Console. A job or venue takes a copy into its fixture library
// (stores/fixtureLibrary.js, useOwn). They belong to no job, so they stay live through the
// company-wide room, joined the first time the list is loaded.
export const useOwnFixturesStore = defineStore('ownFixtures', {
  state: () => ({ items: [] }),
  actions: {
    async load() {
      const { data } = await api.get('/lighting/own-fixtures');
      this.items = data;
      connectLive(this);
    },
    async remove(id) {
      await api.delete(`/lighting/own-fixtures/${id}`);
      this.items = this.items.filter((f) => f.id !== id);
    },
    applyEvent(event) {
      if (event?.type === 'lighting.own_fixture.delete') {
        this.items = this.items.filter((f) => f.id !== event.payload.id);
      } else if (event?.type === 'lighting.own_fixture.upsert') {
        const label = (f) => `${f.manufacturer} ${f.name}`;
        this.items = [...this.items.filter((f) => f.id !== event.payload.id), event.payload].sort((a, b) =>
          label(a).localeCompare(label(b)),
        );
      }
    },
  },
});

let live = null;
function connectLive(store) {
  if (live) {
    ensureInstanceSocket();
    return;
  }
  live = subscribeInstance({
    onEvent: (event) => store.applyEvent(event),
    onReconnect: () => store.load().catch(() => {}),
  });
}
