import { defineStore } from 'pinia';
import { useGraphStore } from '@/stores/graph';
import { elementOfChannel, litChannelIds } from '@/utils/plotSelection';

// The selection shared by the stage plot and the channel list (issue #324): pick an item on the
// plot and its channel rows light up; pick a row and its item is the one selected on the plot.
//
// It is per user and per browser tab on purpose: it lives only in this Pinia store (one per tab),
// is never written to the server and never sent on a socket, so a co-editor's selection never
// moves yours (AGENTS.md §11 covers shared *data*; a selection is not data).
//
// What is stored is only what was picked (`elementId`, a plot_element node id, and/or `channelId`,
// a channel node id); the lit rows are derived from the live graph, so a channel added to or
// removed from the item by a co-editor lights up or drops out without anyone re-selecting.
//
// `graph.selectedDeviceId` stays the inspector's target: the plot page mirrors it into here while
// the plot is shown, and puts the item back into it when the plot is shown again (see
// JobWorkspacePage). The list does not set it, so tapping a row does not open the inspector.
export const useSelectionStore = defineStore('selection', {
  state: () => ({
    elementId: null,
    channelId: null,
    // where the last pick came from ('plot' | 'list' | 'console'): the list scrolls to the lit rows
    // for a pick made on the plot or on the console (PAFL, issue #339), never under the finger of
    // someone tapping rows. A console pick otherwise acts like a list pick.
    origin: null,
    // bumped on every pick, so views can react to "picked again" even when the ids are unchanged
    seq: 0,
  }),
  getters: {
    litChannelIds(state) {
      const graph = useGraphStore();
      return litChannelIds({ elementId: state.elementId, channelId: state.channelId }, graph.devices, graph.edges);
    },
    litSet() {
      return new Set(this.litChannelIds);
    },
  },
  actions: {
    // An item picked on the plot (or any device: only a plot_element has channels to light).
    selectElement(nodeId) {
      const graph = useGraphStore();
      const node = nodeId ? graph.devices.find((d) => d.id === nodeId) : null;
      this.elementId = node?.kind === 'plot_element' ? node.id : null;
      this.channelId = null;
      this.origin = 'plot';
      this.seq += 1;
    },
    // A channel row picked in the list (or, with origin 'console', the channel in PAFL that the list
    // follows): the row, its stereo partner and the item it belongs to.
    selectChannel(channelId, origin = 'list') {
      const graph = useGraphStore();
      this.channelId = channelId || null;
      this.elementId = channelId ? elementOfChannel(channelId, graph.devices, graph.edges) : null;
      this.origin = origin;
      this.seq += 1;
    },
    clear() {
      this.elementId = null;
      this.channelId = null;
      this.origin = null;
      this.seq += 1;
    },
  },
});
