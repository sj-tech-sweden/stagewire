import { onUnmounted } from 'vue';
import { api } from '@/boot/api';

// The socket of one display screen (issue #199). ``path`` is ``/ws/display/pending`` while the screen
// waits for a claim and ``/ws/display`` once paired. The screen's device token is its only credential,
// so it is passed as the ``token`` query parameter and never the operator's login token.
// It reconnects every 3 s, the same as useJobSocket, and ``send`` is a no-op while closed.
export function useDisplaySocket(path, token, onEvent, onStatus = null) {
  let ws = null;
  let retry = null;
  let closed = false;

  function connect() {
    if (!token || ws) return;
    const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
    ws = new WebSocket(`${base}${path}?token=${encodeURIComponent(token)}`);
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

  function send(kind, payload = {}) {
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: kind, payload }));
  }

  function disconnect() {
    closed = true;
    if (retry) clearTimeout(retry);
    ws?.close();
    ws = null;
  }

  onUnmounted(disconnect);
  return { connect, disconnect, send };
}
