import { ref } from 'vue';

// Live-sync status for a page's realtime socket (useJobSocket / useVenueSocket `onStatus`).
//
// The sockets reconnect on their own every 3 s, but the server does not replay what it published
// while a client was away (Wi-Fi drop, a laptop waking from sleep, an API restart or deploy), so a
// page that only applied events would silently stay stale after a reconnect. This tracks the state
// for a visible badge and calls `onReconnect` when the socket comes back after having been closed,
// so the page can reload its data. The first open after loading is not a reconnect: the page has
// just fetched everything itself.
//
// `state`: 'connecting' (never opened yet), 'open', or 'closed' (lost; retrying).
export function useLiveStatus(onReconnect) {
  const state = ref('connecting');
  function onStatus(status) {
    const reconnected = status === 'open' && state.value === 'closed';
    state.value = status === 'open' ? 'open' : 'closed';
    if (reconnected) {
      // a failed reload must not become an unhandled rejection; the next event or reconnect retries
      Promise.resolve()
        .then(onReconnect)
        .catch(() => {});
    }
  }
  return { state, onStatus };
}
