import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';

// Shure LAN discovery (issue #198, phase 3). Unlike the video/ATEM flow there is NO stored
// results endpoint: `shure.discover.result` is a transient `shure.discovery.result` observer
// event, so the UI correlates by request_id on the live socket (see ShureDiscoveryPanel).
// The store is shared so a scan started in the Shure settings is still visible in the
// Add-receiver dialog later in the same browser session.
export const useShureDiscoveryStore = defineStore('shureDiscovery', {
  state: () => ({
    devices: [],
    scanning: false,
    requestId: null,
    scannedAt: null,
    error: '',
  }),
  actions: {
    async scan(utilityId) {
      this.scanning = true;
      this.error = '';
      this.devices = [];
      this.scannedAt = null;
      try {
        const { data } = await api.post('/sync/shure/discover', { utility_id: utilityId });
        this.requestId = data.request_id;
        // Link's UDP sweep takes a couple of seconds. If no answer ever arrives, stop the
        // spinner so the operator can retry instead of watching "Scanning..." forever.
        setTimeout(() => {
          if (this.requestId === data.request_id) {
            this.scanning = false;
            this.requestId = null;
          }
        }, 12000);
      } catch (err) {
        this.scanning = false;
        this.error = apiErrorText(err);
      }
    },
    // Called from the observer socket in ShureDiscoveryPanel. There is no GET fallback, so a
    // result for an older scan is ignored but an unmatched result is still shown (a scan started
    // in another browser tab should be visible here too).
    applyEvent(event) {
      if (event.type !== 'shure.discovery.result') return;
      const payload = event.payload || {};
      if (this.requestId && payload.request_id && payload.request_id !== this.requestId) return;
      this.devices = payload.devices || [];
      this.scanning = false;
      this.scannedAt = Date.now();
      this.requestId = null;
    },
    clear() {
      this.devices = [];
      this.requestId = null;
      this.scanning = false;
      this.error = '';
      this.scannedAt = null;
    },
  },
});
