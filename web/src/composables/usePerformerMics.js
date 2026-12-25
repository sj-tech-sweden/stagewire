import { computed, unref, watch } from 'vue';
import { useMicPlanStore } from '@/stores/micplan';
import { liveMicLabels, tiedLists } from '@/utils/performerMic';

// The mic each tied performer holds in the running song (utils/performerMic.js liveMicLabels):
// element node id -> "Anna · Mic 3", for the stage plot and the 3D view. Only the mic plans that a
// performer points at are read, once each; after that the mic plan store's realtime re-reads
// (`micplan.upsert`, sent when Link reports a new song) keep `live` current with no polling.
export function usePerformerMics(jobId, devices) {
  const micplan = useMicPlanStore();
  const lists = computed(() => tiedLists(unref(devices)));
  watch(
    [lists, () => unref(jobId)],
    ([ids, job]) => {
      if (!job) return;
      for (const id of ids) if (!micplan.plans[id]) micplan.load(job, id).catch(() => {});
    },
    { immediate: true },
  );
  return computed(() => liveMicLabels(unref(devices), micplan.plans));
}
