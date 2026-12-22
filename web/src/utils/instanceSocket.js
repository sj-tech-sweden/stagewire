import { api } from '@/boot/api';

// The company-wide live room (`/ws/instance`, api/app/domains/audio/ws.py publish_instance_event):
// data that belongs to no one job or venue (the channel templates, the job list). One socket per
// browser tab, shared by every listener, opened by the first and kept while any listens. It needs a
// signed-in user (no share token). It reconnects 3 s after a drop, for as long as the user is
// signed in; after a reconnect each listener's `onReconnect` runs, so it can read again whatever
// it may have missed while the socket was down.

const listeners = new Set();
let socket = null;
let retry = null;
let openedBefore = false;

function connect() {
  const token = localStorage.getItem('sw_access_token');
  if (!token || socket || typeof WebSocket === 'undefined' || !listeners.size) return;
  const base = (api.defaults.baseURL || '').replace(/^http/, 'ws');
  socket = new WebSocket(`${base}/ws/instance?token=${encodeURIComponent(token)}`);
  socket.onopen = () => {
    if (openedBefore) listeners.forEach((l) => l.onReconnect?.());
    openedBefore = true;
  };
  socket.onmessage = (ev) => {
    let event;
    try {
      event = JSON.parse(ev.data);
    } catch {
      return; // a malformed frame
    }
    listeners.forEach((l) => l.onEvent?.(event));
  };
  socket.onclose = () => {
    socket = null;
    if (retry) clearTimeout(retry);
    retry = setTimeout(() => {
      retry = null;
      connect();
    }, 3000);
  };
  socket.onerror = () => socket?.close();
}

// listener: { onEvent(event), onReconnect() }. Returns the function that stops listening.
export function subscribeInstance(listener) {
  listeners.add(listener);
  connect();
  return () => {
    listeners.delete(listener);
    if (!listeners.size && socket) {
      const closing = socket;
      socket = null;
      closing.onclose = null;
      closing.close();
    }
  };
}

// Open the socket again if it is down for good (it stops retrying while signed out): a store that
// keeps listening across a sign-out calls this when it loads again after the next sign-in.
export function ensureInstanceSocket() {
  connect();
}
