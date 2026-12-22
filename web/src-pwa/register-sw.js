import { register } from 'register-service-worker'
import { swUpdate } from '../src/utils/offline/swUpdate'

// The service worker keeps the app shell (HTML, JS, CSS, icons) on the device, so the installed
// app opens with no network (issue #380). It never caches API answers: job data for offline use is
// kept by app code in IndexedDB (src/utils/offline/cache.js) and cleared on sign-out.
//
// A new deploy installs a new worker that waits (skipWaiting is off in quasar.config.js), so a
// page never runs old code against new files. The app shows "New version, reload"
// (src/App.vue); reloading tells the waiting worker to take over and then loads the new version.

register(import.meta.env.QUASAR_SERVICE_WORKER_FILE, {
  updated(registration) {
    swUpdate.waiting = registration.waiting || null
  },
  error(err) {
    console.error('Service worker registration failed:', err)
  },
})
