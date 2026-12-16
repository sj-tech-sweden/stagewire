import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';

// How long a scan may go without any word from Link (accepted request, progress, result) before
// the spinner stops. Reset by every progress event, so a long typed range that keeps reporting
// is never cut off, while a Link that never answers stops "Scanning..." after this long.
export const SCAN_IDLE_TIMEOUT_MS = 12000;

// requestId while the discover POST is in flight; events that arrive meanwhile wait in `held`
// (module-level: transient plumbing, not state any view renders).
const PENDING = 'pending';
let held = [];

// Shure LAN discovery (issue #198, phase 3). Unlike the video/ATEM flow there is NO stored
// results endpoint: `shure.discover.result` is a transient `shure.discovery.result` observer
// event, so the UI correlates by request_id on the live socket (see ShureDiscoveryPanel).
// The store is shared so a scan started in the Shure settings is still visible in the
// Add-receiver dialog later in the same browser session.
//
// Link protocol 27+ also sweeps an IP range and sends `shure.discovery.progress` while it runs:
// `ranges` (what is being scanned), `scanned` / `total` (addresses) and `found`. An older Link
// sends no progress, so `total` stays 0 and the panel shows an indeterminate bar instead.
export const useShureDiscoveryStore = defineStore('shureDiscovery', {
  state: () => ({
    devices: [],
    scanning: false,
    requestId: null,
    scannedAt: null,
    error: '',
    // The range text the operator asked for ('' = the Link computer's own network).
    requested: '',
    ranges: [],
    scanned: 0,
    total: 0,
    found: 0,
    timer: null,
  }),
  actions: {
    async scan(utilityId, ranges = '') {
      this.scanning = true;
      this.error = '';
      this.devices = [];
      this.scannedAt = null;
      this.requested = String(ranges || '').trim();
      this.ranges = [];
      this.scanned = 0;
      this.total = 0;
      this.found = 0;
      // Until the API answers with the real id we cannot tell our scan's events from an older
      // scan's, and a fast Link can answer before the POST returns. So hold them, and replay
      // the ones that carry our id once it is known.
      this.requestId = PENDING;
      held = [];
      try {
        const { data } = await api.post('/sync/shure/discover', {
          utility_id: utilityId,
          ranges: this.requested,
        });
        this.requestId = data.request_id;
        this.armTimeout();
        const early = held;
        held = [];
        early.forEach((event) => this.applyEvent(event));
      } catch (err) {
        held = [];
        this.scanning = false;
        this.requestId = null;
        this.error = apiErrorText(err);
      }
    },
    // (Re)start the idle watchdog for the scan in flight.
    armTimeout() {
      if (this.timer) clearTimeout(this.timer);
      const requestId = this.requestId;
      this.timer = setTimeout(() => {
        this.timer = null;
        if (this.scanning && this.requestId === requestId) {
          this.scanning = false;
          this.requestId = null;
          this.error = 'timeout';
        }
      }, SCAN_IDLE_TIMEOUT_MS);
    },
    // Called from the observer socket in ShureDiscoveryPanel. There is no GET fallback, so a
    // result for an older scan is ignored but an unmatched result is still shown (a scan started
    // in another browser tab should be visible here too).
    applyEvent(event) {
      if (this.requestId === PENDING) {
        held.push(event);
        return;
      }
      const payload = event.payload || {};
      if (event.type === 'shure.discovery.progress') {
        // Progress only means something for the scan this browser is waiting on.
        if (!this.scanning || (this.requestId && payload.request_id !== this.requestId)) return;
        this.ranges = payload.ranges || [];
        this.scanned = Number(payload.scanned) || 0;
        this.total = Number(payload.total) || 0;
        this.found = Number(payload.found) || 0;
        this.armTimeout();
        return;
      }
      if (event.type !== 'shure.discovery.result') return;
      if (this.requestId && payload.request_id && payload.request_id !== this.requestId) return;
      if (this.timer) clearTimeout(this.timer);
      this.timer = null;
      this.devices = payload.devices || [];
      this.ranges = payload.ranges || [];
      this.total = Number(payload.total) || 0;
      this.scanned = Number(payload.scanned) || this.total;
      this.found = this.devices.length;
      this.error = payload.error || '';
      this.scanning = false;
      this.scannedAt = Date.now();
      this.requestId = null;
    },
    clear() {
      if (this.timer) clearTimeout(this.timer);
      this.$reset();
    },
  },
});
