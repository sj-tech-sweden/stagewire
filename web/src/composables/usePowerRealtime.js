import { onBeforeUnmount, ref, watch } from 'vue';

// Venue power (outlets and power groups) is shown by several components that load it themselves:
// the Power panel, the rigging editor, the map. Only the page owns the realtime socket, so the page
// calls `powerChanged()` for every `outlet.*` / `power_group.*` event (api venues/router.py
// `_publish_power`), and each component that loads power data reloads on `onPowerChanged`. Before
// this, the Power panel and the rigging editor kept showing a group someone else had renamed or
// deleted until the page was reloaded.
const version = ref(0);

export function powerChanged() {
  version.value += 1;
}

// Calls `reload` after power changed elsewhere. A delete sends a burst of events (the group, its
// outlets, its child boards), so the reload waits for the burst to end and runs once.
export function onPowerChanged(reload, waitMs = 150) {
  let timer = null;
  const stop = watch(version, () => {
    clearTimeout(timer);
    timer = setTimeout(reload, waitMs);
  });
  onBeforeUnmount(() => {
    clearTimeout(timer);
    stop();
  });
}
