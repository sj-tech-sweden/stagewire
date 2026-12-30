import { computed, onBeforeUnmount, ref, unref, watch } from 'vue';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import { newMonitorWatcher, useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useAuthStore } from '@/stores/auth';
import { darkFixtures, hasLayout, liveFixtures } from '@/utils/fixtureVisual';

// Live light in the 3D view: asks the job's linked Link to listen to every universe the drawn
// fixtures are patched on (the live DMX monitor, Link protocol 39) and renews that while the view
// is on. The levels arrive in the lighting network store from `lighting.monitor.frame`, so the
// view only reads them; a viewer (read-only) can't start it but sees the light while an editor has
// it running. Link stops a universe 30 s after the last renewal, so closing the view needs no stop
// call (which would also cut off the DMX monitor table if someone has the same universe open).
//
// A lighting console that is connected to the job itself (Stagewire Console) comes first: it sends
// the levels of its own universes while a view follows, so no Link is asked and none is needed.
export const LIVE_MIN_PROTOCOL = 39;
export const WIDE_PROTOCOL = 40; // up to 16 universes at once, 4 before
export const RATE_PROTOCOL = 41; // takes a `rate` (updates a second, up to 30); 10 before
const DESK_RATE = 25; // what a connected console sends, whatever the view asks
const RENEW_MS = 10000;

export function useLiveLight(jobId, devices) {
  const store = useLightingNetworkStore();
  const syncStore = useSyncUtilitiesStore();
  const library = useFixtureLibraryStore();
  const auth = useAuthStore();
  const key = () => String(unref(jobId) ?? '');

  const linkedIds = computed(() => store.links.filter((l) => l.job_id === key()).map((l) => l.utility_id));
  const linked = computed(() => syncStore.utilities.filter((u) => linkedIds.value.includes(u.id) && u.connected));
  const utility = computed(() => linked.value.find((u) => (u.capabilities?.protocol ?? 0) >= LIVE_MIN_PROTOCOL) || null);
  const desk = computed(() => store.consoleFor(key()));
  const linkedOld = computed(() => !utility.value && linked.value.length > 0);
  const cap = computed(() => ((utility.value?.capabilities?.protocol ?? 0) >= WIDE_PROTOCOL ? 16 : 4));

  // mode id -> mode, from the job's fixture library (the modes carry the 3D layout)
  const modes = computed(() => {
    const out = {};
    if (library.ctx?.kind !== 'job' || library.ctx.id !== key()) return out;
    for (const type of library.types) for (const m of type.modes || []) out[m.id] = m;
    return out;
  });
  const fixtures = computed(() => liveFixtures(unref(devices) || [], modes.value));
  const drawable = computed(() => fixtures.value.filter((f) => hasLayout(f.visual)));
  const dark = computed(() => darkFixtures(fixtures.value));
  const universes = computed(() => [...new Set(drawable.value.map((f) => f.universe))].sort((a, b) => a - b));
  const watched = computed(() => (desk.value ? universes.value : universes.value.slice(0, cap.value)));
  const overCap = computed(() => universes.value.slice(watched.value.length));

  // Updates a second to ask Link for: the view sets it from what its device can draw
  // (utils/frameRate.js); an older Link sends 10 whatever is asked, which `updateRate` reports.
  const rate = ref(10);
  const updateRate = computed(() =>
    desk.value ? DESK_RATE : (utility.value?.capabilities?.protocol ?? 0) >= RATE_PROTOCOL ? rate.value : 10,
  );
  const on = ref(false);
  const watcher = newMonitorWatcher();
  const error = ref('');
  let timer = null;

  async function prepare() {
    const loads = [];
    if (key()) loads.push(store.loadConsole(key()).catch(() => {}));
    if (!store.links.length) loads.push(store.loadLinks().catch(() => {}));
    if (!syncStore.utilities.length) loads.push(syncStore.load().catch(() => {}));
    if (key()) loads.push(library.fetch({ kind: 'job', id: key() }).catch(() => {}));
    await Promise.all(loads);
  }

  async function renew() {
    if (!on.value || desk.value || !utility.value || !watched.value.length) return;
    error.value = await store.watchMonitor(key(), {
      utilityId: utility.value.id,
      universes: watched.value,
      artnetBase: store.reportFor(key())?.artnet_base ?? 1,
      rate: rate.value,
      watcher,
    });
  }
  // a new rate is asked for at once, not at the next renewal
  function setRate(value) {
    if (value === rate.value) return;
    rate.value = value;
    renew();
  }

  async function start() {
    if (!on.value) store.followMonitor();
    on.value = true;
    error.value = '';
    await prepare();
    // Before the universes are asked for, so a fixture that gets its layout here is lit at once.
    // Without it (a viewer, or it fails) the status line says which fixtures lack one.
    if (auth.canEdit && dark.value.noLayout.length) await library.fillKnownLayouts({ kind: 'job', id: key() }).catch(() => {});
    if (!on.value) return; // turned off, or closed, meanwhile
    await renew();
    clearInterval(timer);
    timer = setInterval(renew, RENEW_MS);
  }

  // Stopping asks Link to stop only the universes no other open view still watches (watcher).
  function stop() {
    if (!on.value) return;
    on.value = false;
    clearInterval(timer);
    timer = null;
    store.unfollowMonitor();
    if (utility.value && watched.value.length) store.stopMonitor(key(), utility.value.id, watched.value, watcher);
  }

  // the console left while the view is open: go on with what the job's Link hears, if it has one
  watch(desk, renew);
  onBeforeUnmount(stop);

  // universe -> { levels, sources, at } as the monitor last heard it
  const frames = () => store.monitorFor(key());

  return {
    on,
    error,
    utility,
    desk,
    linkedOld,
    fixtures,
    drawable,
    dark,
    universes,
    watched,
    overCap,
    modes,
    frames,
    prepare,
    start,
    stop,
    renew,
    rate,
    updateRate,
    setRate,
  };
}
