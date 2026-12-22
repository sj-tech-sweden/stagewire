import { computed } from 'vue';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';

// Identify (Link protocol 37) for one job, shared by the identify bar and the fixture rows on the
// Lights tab. Output goes through the Link linked to the job's lighting; it has to be connected and
// new enough. The API answers 422 "Set the identify channel ..." when the fixture's mode has no
// identify channel yet: then `needsChannel` holds the row so the bar can ask for it.
export const IDENTIFY_MIN_PROTOCOL = 37;

export function useLightingIdentify(jobId) {
  const store = useLightingNetworkStore();
  const syncStore = useSyncUtilitiesStore();
  const key = () => String(jobId.value ?? jobId);

  const utility = computed(() => {
    const ids = store.links.filter((l) => l.job_id === key()).map((l) => l.utility_id);
    return (
      syncStore.utilities.find(
        (u) => ids.includes(u.id) && u.connected && (u.capabilities?.protocol ?? 0) >= IDENTIFY_MIN_PROTOCOL,
      ) || null
    );
  });
  const linkedOld = computed(() => {
    const ids = store.links.filter((l) => l.job_id === key()).map((l) => l.utility_id);
    return syncStore.utilities.some(
      (u) => ids.includes(u.id) && u.connected && (u.capabilities?.protocol ?? 0) < IDENTIFY_MIN_PROTOCOL,
    );
  });
  const armed = computed(() => store.identifyArmedFor(key()));
  const status = computed(() => store.identifyFor(key()));
  const minutes = computed(() => store.identifyMinutes[key()] || 10);

  async function identify(row) {
    if (!utility.value) return '';
    const fixtureId = row?.attributes?.fixture_id || row?.id;
    const error = await store.startIdentify(key(), {
      utilityId: utility.value.id,
      fixtureId,
      minutes: minutes.value,
    });
    if (error && /identify channel/i.test(error)) {
      store.identifyNeedsChannel[key()] = row;
    }
    return error;
  }

  async function setArmed(on) {
    store.setIdentifyArmed(key(), on);
    if (!on && status.value.active && utility.value) {
      await store.stopIdentify(key(), utility.value.id);
    }
  }

  async function stop() {
    const id = status.value.utility_id || utility.value?.id;
    if (id) await store.stopIdentify(key(), id);
  }

  return { utility, linkedOld, armed, status, minutes, identify, setArmed, stop };
}
