import { onUnmounted } from 'vue';
import { api } from '@/boot/api';

export function useJobSocket(jobId, onEvent, shareToken = null, onStatus = null) {
  let ws = null;
  let retry = null;
  let closed = false;

  function connect() {
    const token = shareToken || localStorage.getItem('sw_access_token');
    if (!token || ws) return;
    const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
    ws = new WebSocket(`${base}/ws/jobs/${jobId}?token=${encodeURIComponent(token)}`);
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

  // The job socket is receive-only except for `mixer.watch` / `mixer.unwatch` (issue #342: the mic
  // plan views ask for live meters). False when the socket is not open; the caller re-sends on open.
  function send(message) {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(message));
    return true;
  }

  onUnmounted(disconnect);
  return { connect, disconnect, send };
}
