import { computed } from 'vue';
import { useGraphStore } from '@/stores/graph';
import { useSelectionStore } from '@/stores/selection';
import { legacyId } from '@/utils/graphLegacy';

// The channels lit by the plot/list selection (issue #324), for views that are not built on graph
// nodes: the console panel (soft patch, faders) and the mic plan read the legacy channel API, whose
// ids are the channels' legacy ids. The set holds both the node id and the legacy id of every lit
// channel, so `has(id)` works whichever kind a view carries. These views only show the highlight:
// a tap there already means something (patch, tick a mic), so it never changes the selection.
export function useLitChannels() {
  const graph = useGraphStore();
  const selection = useSelectionStore();
  return computed(() => {
    const out = new Set();
    const byId = new Map(graph.devices.map((d) => [d.id, d]));
    for (const id of selection.litChannelIds) {
      out.add(id);
      const node = byId.get(id);
      if (node) out.add(String(legacyId(node)));
    }
    return out;
  });
}
