import { defineStore } from 'pinia';

// Live meter levels for the mic plan views (issue #342). Link sends them only while someone is
// watching, so a view that shows meters calls `watch()` while it is mounted and `unwatch()` when it
// goes. While anything watches, the page's job socket sends `mixer.watch` every WATCH_EVERY_MS: that
// keeps this tab in the server's meters room and keeps the job marked as watched (the server forgets
// it after 20 s). Levels then arrive as `mixer.levels` on the same socket, one section per list.
//
// Per tab and never stored: a meter is the state of a show happening now, not shared data.
const WATCH_EVERY_MS = 8000;

export const useMixerLevelsStore = defineStore('mixerLevels', {
  state: () => ({
    // list id -> { channels: [{ number, level, peak }], received_at, arrived_at }
    sections: {},
    watchers: 0,
  }),
  actions: {
    // The page that owns the job socket hands over its `send`, and calls `opened()` on (re)connect.
    setSender(send) {
      this._send = send;
      this.opened();
    },
    opened() {
      if (this.watchers > 0) this._ping();
    },
    watch() {
      this.watchers += 1;
      if (this.watchers === 1) {
        this._ping();
        this._timer = setInterval(() => this._ping(), WATCH_EVERY_MS);
      }
    },
    unwatch() {
      this.watchers = Math.max(0, this.watchers - 1);
      if (this.watchers === 0) {
        clearInterval(this._timer);
        this._timer = null;
        this._send?.({ type: 'mixer.unwatch', payload: {} });
      }
    },
    // A `mixer.levels` event. Stamped with this tab's clock on arrival, so staleness does not
    // depend on the server's clock (see utils/displayMeter.js).
    apply(payload) {
      if (!payload?.list_id) return;
      this.sections = { ...this.sections, [payload.list_id]: { ...payload, arrived_at: Date.now() } };
    },
    _ping() {
      this._send?.({ type: 'mixer.watch', payload: {} });
    },
  },
});
