import { onUnmounted } from 'vue';
import { api } from '@/boot/api';

// Read-only observer socket for the "Sync utilities" page. Logged-in users see
// presence and push status; they cannot act as a utility on this connection.
export function useSyncUtilitiesSocket(onEvent, onStatus = null) {
  let ws = null;
  let retry = null;
  let closed = false;

  function connect() {
    const token = localStorage.getItem('sw_access_token');
    if (!token || ws) return;
    const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
    ws = new WebSocket(`${base}/ws/sync-utilities?token=${encodeURIComponent(token)}`);
    ws.onopen = () => onStatus?.('open');
    ws.onmessage = (ev) => {
      try {
        onEvent(JSON.parse(ev.data));
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onclose = () => {
      onStatus?.('closed');
      ws = null;
      if (!closed) retry = setTimeout(connect, 3000);
    };
    ws.onerror = () => ws?.close();
  }

  function disconnect() {
    closed = true;
    if (retry) clearTimeout(retry);
    ws?.close();
    ws = null;
  }

  onUnmounted(disconnect);
  return { connect, disconnect };
}
