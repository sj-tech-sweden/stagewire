import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { ensureInstanceSocket, subscribeInstance } from '@/utils/instanceSocket';

// Company-wide channel templates (issue #323): which channels a plot item brings with it when it is
// placed ("Drum kit" -> Standard: Kick, Snare, Hi-Hat, ... / Jazz / Metal). One set for the whole
// company, kept by the server (`/settings/channel-templates`, edited by admins in Settings).
//
// Realtime: templates are not tied to one job or venue, so they live in the company-wide room
// (`/ws/instance`, utils/instanceSocket.js). The store joins that room the first time templates are loaded and keeps it
// for the session, so the add dialog in a job and the Settings editor follow an admin's save live.
// The socket only needs a logged-in user (no share token: the crew view never places items).
export const useChannelTemplatesStore = defineStore('channelTemplates', {
  state: () => ({
    items: [],
    loaded: false,
    loading: null,
  }),
  getters: {
    byType: (state) => new Map(state.items.map((item) => [item.item_type, item])),
  },
  actions: {
    // Load once (concurrent callers share the request) and join the live room. A failure leaves
    // the store empty: placing an item then simply adds it without channels, as before #323.
    async ensureLoaded() {
      if (this.loaded) return this.items;
      if (!this.loading) {
        this.loading = this.load().finally(() => {
          this.loading = null;
        });
      }
      await this.loading;
      return this.items;
    },
    async load() {
      const { data } = await api.get('/settings/channel-templates');
      this.items = data.items || [];
      this.loaded = true;
      connectLive(this);
      return this.items;
    },
    // The template for an item type, or null when it has none (a riser, a speaker, ...).
    item(itemType) {
      return this.byType.get(itemType) || null;
    },
    defaultVariant(itemType) {
      const item = this.item(itemType);
      return item?.variants.find((v) => v.default) || item?.variants[0] || null;
    },
    async save(items) {
      const { data } = await api.put('/settings/channel-templates', { items });
      this.items = data.items;
      this.loaded = true;
      return data.items;
    },
    async reset() {
      const { data } = await api.delete('/settings/channel-templates');
      this.items = data.items;
      return data.items;
    },
    applyEvent(event) {
      if (event?.type === 'channel_templates.update' && Array.isArray(event.payload?.items)) {
        this.items = event.payload.items;
        this.loaded = true;
      }
    },
  },
});

// Joined once, for the session: a reconnect reads the set again, so a save made while this tab
// was offline is not missed. The socket can be back before the API answers again (a restart), so
// a failed read is tried again every 3 s while someone is signed in.
let live = null;
let reloadTimer = null;
function reloadUntilDone(store) {
  clearTimeout(reloadTimer);
  store.load().catch(() => {
    if (localStorage.getItem('sw_access_token')) reloadTimer = setTimeout(() => reloadUntilDone(store), 3000);
  });
}
function connectLive(store) {
  if (live) {
    ensureInstanceSocket();
    return;
  }
  live = subscribeInstance({
    onEvent: (event) => store.applyEvent(event),
    onReconnect: () => reloadUntilDone(store),
  });
}
