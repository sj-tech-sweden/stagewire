import { defineStore } from 'pinia';
import { useGraphStore } from '@/stores/graph';
import { useSelectionStore } from '@/stores/selection';

// "Follow console" (issue #339): the channel list follows the input in PAFL on the console.
//
// Stagewire Link reads PAFL from Mixing Station (Mixing Station exposes no selected channel) and
// sends `mixer.selection {list_id, numbers}` on the job socket whenever it changes. With following
// on, the channel with those numbers in the followed list becomes the shared selection
// (stores/selection.js, origin 'console'): its rows light up and its plot item is selected. An
// empty `numbers` (nothing in PAFL, several inputs in PAFL, or a channel this list does not have)
// clears the selection: it never guesses.
//
// Off by default and per tab, like the selection itself: it lives only in this store, is never
// stored on the server and never sent anywhere. A pick made by hand (a row, a plot item) turns it
// off for the tab, so the console and the person at the screen never fight over the selection.
export const useConsoleFollowStore = defineStore('consoleFollow', {
  state: () => ({
    // the channel list being followed, or null when following is off
    listId: null,
  }),
  actions: {
    start(listId) {
      this.listId = listId || null;
    },
    stop() {
      this.listId = null;
    },
    // A `mixer.selection` event from the job socket.
    apply(payload) {
      if (!this.listId || payload?.list_id !== this.listId) return;
      const numbers = new Set((payload.numbers || []).map(Number));
      const graph = useGraphStore();
      // the lowest number: for both legs of a native stereo input that is the left leg, and the
      // shared selection lights its partner too
      const channel = graph.devices
        .filter(
          (d) => d.kind === 'channel' && d.attributes?.list_id === this.listId && numbers.has(Number(d.attributes?.channel_number)),
        )
        .sort((a, b) => a.attributes.channel_number - b.attributes.channel_number)[0];
      const selection = useSelectionStore();
      if (channel) selection.selectChannel(channel.id, 'console');
      else if (selection.channelId || selection.elementId) selection.clear();
    },
  },
});
