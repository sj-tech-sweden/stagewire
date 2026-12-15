import { defineStore } from 'pinia';
import { api } from '@/boot/api';

// Company-wide channel templates (issue #323): which channels a plot item brings with it when it is
// placed ("Drum kit" -> Standard: Kick, Snare, Hi-Hat, ... / Jazz / Metal). One set for the whole
// company, kept by the server (`/settings/channel-templates`, edited by admins in Settings).
//
// Realtime: templates are not tied to one job or venue, so they live in the company-wide room
// (`/ws/instance`). The store opens that socket the first time templates are loaded and keeps it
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

// One socket per browser tab, for as long as the user is logged in. It reconnects after 3s like the
// job and venue sockets, and stops trying once the user has logged out (no token).
let socket = null;
let retry = null;
function connectLive(store) {
  const token = localStorage.getItem('sw_access_token');
  if (!token || socket || typeof WebSocket === 'undefined') return;
  const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
  socket = new WebSocket(`${base}/ws/instance?token=${encodeURIComponent(token)}`);
  socket.onmessage = (ev) => {
    try {
      store.applyEvent(JSON.parse(ev.data));
    } catch {
      /* ignore malformed frames */
    }
  };
  socket.onclose = () => {
    socket = null;
    reconnectLater(store);
  };
  socket.onerror = () => socket?.close();
}

// A reconnect after a gap re-reads the set (load() opens the socket again), so a save made while
// this tab was offline is not missed. A failed read (the API still restarting) tries again 3s
// later, for as long as the user is logged in.
function reconnectLater(store) {
  if (retry) clearTimeout(retry);
  retry = setTimeout(() => {
    retry = null;
    if (!localStorage.getItem('sw_access_token')) return;
    store.load().catch(() => reconnectLater(store));
  }, 3000);
}
