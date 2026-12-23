import { api } from '@/boot/api';
import { withRetry } from '@/utils/retry';

// Which integrations are on, as GET /settings/integrations tells every signed-in user. The full
// settings (/settings/stockwire, /netbox) are admin-only, so reading the flag from them hid every
// Stockwire and NetBox control from managers and viewers. The stockwire and netbox stores load at
// the same moment, so they share one request.
let inFlight = null;

export function loadEnabledIntegrations() {
  if (!inFlight) {
    inFlight = withRetry(() => api.get('/settings/integrations'))
      .then(({ data }) => data)
      .finally(() => {
        inFlight = null;
      });
  }
  return inFlight;
}
