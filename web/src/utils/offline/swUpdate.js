import { reactive } from 'vue';

// A new version of the app has been installed by the service worker and is waiting
// (src-pwa/register-sw.js sets `waiting`). App.vue shows "New version, reload" while it is set.
export const swUpdate = reactive({ waiting: null });

// Let the waiting worker take over, then reload into the new version once it controls the page.
export function applyUpdate() {
  const worker = swUpdate.waiting;
  if (!worker || typeof navigator === 'undefined' || !navigator.serviceWorker) {
    window.location.reload();
    return;
  }
  let reloaded = false;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (reloaded) return;
    reloaded = true;
    window.location.reload();
  });
  // Workbox's GenerateSW worker listens for this message when skipWaiting is off
  worker.postMessage({ type: 'SKIP_WAITING' });
}
