import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';

// The Lights tab's network check (Link protocol 34). The report is REALTIME ONLY: Link listens
// for a few seconds, the API compares what it heard with the plan and publishes
// `lighting.network.result` into the job room, so everyone on the job sees the same latest report.
// Nothing is stored server-side; a reload shows no report until the check is run again.
//
// How long past the requested listening time to wait for an answer before saying Link never
// replied (a Link on a slow socket, or one that dropped while listening).
export const CHECK_GRACE_MS = 10000;
// The RDM read: how long without any word from Link (no progress, no result) before giving up.
export const RDM_IDLE_MS = 20000;
// One RDM address change (protocol 36): Link asks the nodes again (about 3 s), reads, sets and
// reads back, so an answer normally comes within 10 s.
export const RDM_SET_WAIT_MS = 25000;

// Asking to follow live DMX is repeated this often while a view is open: a lighting console connected
// to the job sends for a while after each time (api lighting/live_console.py WANTED_SECONDS).
export const FOLLOW_AGAIN_MS = 10000;

// A random id for one open view that watches the live DMX monitor (watchMonitor / stopMonitor).
export const newMonitorWatcher = () =>
  globalThis.crypto?.randomUUID?.() ?? `w${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`;

export const useLightingNetworkStore = defineStore('lightingNetwork', {
  state: () => ({
    // open views that show live DMX in this tab (followMonitor)
    monitorFollowers: 0,
    // job id -> the latest report for that job
    reports: {},
    // job id -> { requestId, timer } while this browser waits for its own check
    pending: {},
    // job id -> error text of the last failed request ('timeout' when Link never answered)
    errors: {},
    // Every lighting link (which Link serves which job's lighting; one job per Link). All of them,
    // not only this job's, so the Link picker can say what each Link is already on.
    links: [],
    // The RDM patch check (Link protocol 35), the same realtime-only shape as the network report:
    // job id -> latest report, job id -> {requestId, timer, read, total} while waiting.
    rdmReports: {},
    rdmPending: {},
    rdmErrors: {},
    // One RDM address change per job at a time (protocol 36), realtime too: everyone on the job
    // sees `lighting.rdm.set.pending` and the outcome, `lighting.rdm.set.result`.
    // job id -> { requestId, uid, label, address, port_address, timer } while a change runs
    rdmSetPending: {},
    // job id -> the last outcome (the result payload, or { error } when the request failed here)
    rdmSetResults: {},
    // Identify (protocol 37). job id -> the last status Link reported ({active, label, universe,
    // address, until, mirrored, by, utility_name, error}); shared through the job room and cached
    // by the API, so a page opened later still sees a running identify.
    identify: {},
    // job id -> true while this browser has identify switched on (tapping a fixture flashes it).
    identifyArmed: {},
    // job id -> error text of this browser's last identify request
    identifyErrors: {},
    // job id -> how long identify runs per tap (minutes), and the fixture row whose mode needs an
    // identify channel before it can flash (the identify bar asks for it).
    identifyMinutes: {},
    identifyNeedsChannel: {},
    // Live DMX monitor (Link protocol 39): job id -> universe -> { levels (512), sources, fight,
    // at }. Realtime only, from `lighting.monitor.frame`; nothing is stored on the server.
    monitor: {},
    monitorErrors: {},
    // job id -> { online, name }: the lighting console (Stagewire Console) connected to the job,
    // which sends its levels itself, without a Link.
    consoles: {},
  }),
  getters: {
    reportFor: (state) => (jobId) => state.reports[String(jobId)] || null,
    checking: (state) => (jobId) => !!state.pending[String(jobId)],
    errorFor: (state) => (jobId) => state.errors[String(jobId)] || '',
    rdmReportFor: (state) => (jobId) => state.rdmReports[String(jobId)] || null,
    rdmProgress: (state) => (jobId) => state.rdmPending[String(jobId)] || null,
    rdmErrorFor: (state) => (jobId) => state.rdmErrors[String(jobId)] || '',
    rdmSetPendingFor: (state) => (jobId) => state.rdmSetPending[String(jobId)] || null,
    rdmSetResultFor: (state) => (jobId) => state.rdmSetResults[String(jobId)] || null,
    monitorFor: (state) => (jobId) => state.monitor[String(jobId)] || {},
    consoleFor: (state) => (jobId) => (state.consoles[String(jobId)]?.online ? state.consoles[String(jobId)] : null),
    identifyFor: (state) => (jobId) => state.identify[String(jobId)] || { active: false },
    identifyArmedFor: (state) => (jobId) => !!state.identifyArmed[String(jobId)],
    identifyErrorFor: (state) => (jobId) => state.identifyErrors[String(jobId)] || '',
  },
  actions: {
    async loadLinks() {
      const { data } = await api.get('/lighting/links');
      this.links = data || [];
    },
    // Linking moves the Link off any other job (the API replaces its row), so drop that row here.
    async link(jobId, utilityId) {
      const { data } = await api.post('/lighting/links', { utility_id: utilityId, job_id: jobId });
      this.applyLink({ type: 'lighting.link.upsert', payload: data });
      return data;
    },
    async unlink(link) {
      await api.delete(`/lighting/links/${link.id}`);
      this.applyLink({ type: 'lighting.link.delete', payload: { id: link.id } });
    },
    // `lighting.link.upsert` / `lighting.link.delete` from the job room (AGENTS.md section 11).
    applyLink(event) {
      const payload = event?.payload || {};
      if (event?.type === 'lighting.link.delete') {
        this.links = this.links.filter((link) => link.id !== payload.id);
      } else if (event?.type === 'lighting.link.upsert' && payload.id) {
        this.links = [
          ...this.links.filter((link) => link.id !== payload.id && link.utility_id !== payload.utility_id),
          payload,
        ];
      }
    },
    async check(jobId, { utilityId, seconds = 3, artnetBase = 1 }) {
      const key = String(jobId);
      this.stop(key);
      this.errors[key] = '';
      this.pending[key] = { requestId: null, timer: null };
      try {
        const { data } = await api.post(`/jobs/${key}/lighting/network-check`, {
          utility_id: utilityId,
          seconds,
          artnet_base: artnetBase,
        });
        const pending = this.pending[key];
        // The answer may already have landed while the POST was in flight.
        if (!pending) return;
        pending.requestId = data.request_id;
        pending.timer = setTimeout(() => {
          if (this.pending[key]?.requestId === data.request_id) {
            delete this.pending[key];
            this.errors[key] = 'timeout';
          }
        }, seconds * 1000 + CHECK_GRACE_MS);
      } catch (err) {
        delete this.pending[key];
        this.errors[key] = apiErrorText(err);
      }
    },
    async checkRdm(jobId, { utilityId, artnetBase = 1 }) {
      const key = String(jobId);
      this.stopRdm(key);
      this.rdmErrors[key] = '';
      this.rdmPending[key] = { requestId: null, timer: null, read: 0, total: 0 };
      try {
        const { data } = await api.post(`/jobs/${key}/lighting/rdm-check`, {
          utility_id: utilityId,
          artnet_base: artnetBase,
        });
        const pending = this.rdmPending[key];
        if (!pending) return;
        pending.requestId = data.request_id;
        this.armRdm(key);
      } catch (err) {
        delete this.rdmPending[key];
        this.rdmErrors[key] = apiErrorText(err);
      }
    },
    // A read of a big rig can take a while; every progress frame restarts this idle watchdog, so
    // only a Link that goes silent ends the wait.
    armRdm(key) {
      const pending = this.rdmPending[key];
      if (!pending) return;
      if (pending.timer) clearTimeout(pending.timer);
      const requestId = pending.requestId;
      pending.timer = setTimeout(() => {
        if (this.rdmPending[key]?.requestId === requestId) {
          delete this.rdmPending[key];
          this.rdmErrors[key] = 'timeout';
        }
      }, RDM_IDLE_MS);
    },
    applyRdm(event, fallbackJobId = null) {
      const key = String(fallbackJobId ?? '');
      if (!key) return;
      const payload = event?.payload || {};
      if (event?.type === 'lighting.rdm.progress') {
        const pending = this.rdmPending[key];
        if (!pending || (pending.requestId && pending.requestId !== payload.request_id)) return;
        pending.read = Number(payload.read) || 0;
        pending.total = Number(payload.total) || 0;
        this.armRdm(key);
        return;
      }
      if (event?.type !== 'lighting.rdm.result') return;
      this.rdmReports[key] = payload;
      this.stopRdm(key);
      this.rdmErrors[key] = '';
    },
    // Ask the linked Link to set ONE device's start address to the fixture's patch address. The API
    // takes the address from the fixture, so only the device and the fixture are sent.
    async setRdmAddress(jobId, { utilityId, artnetBase = 1, device, fixture }) {
      const key = String(jobId);
      delete this.rdmSetResults[key];
      try {
        const { data } = await api.post(`/jobs/${key}/lighting/rdm-set`, {
          utility_id: utilityId,
          uid: device.uid,
          port_address: device.port_address,
          fixture_id: fixture.id,
          artnet_base: artnetBase,
        });
        // The pending event may already have arrived through the job room; this is the same.
        this.applyRdmSet({ type: 'lighting.rdm.set.pending', payload: data }, key);
        return data;
      } catch (err) {
        this.rdmSetResults[key] = { ok: false, error: apiErrorText(err), uid: device.uid, label: fixture.label };
        return null;
      }
    },
    // `lighting.rdm.set.pending` / `lighting.rdm.set.result` from the job room.
    applyRdmSet(event, fallbackJobId = null) {
      const key = String(fallbackJobId ?? '');
      if (!key) return;
      const payload = event?.payload || {};
      if (event?.type === 'lighting.rdm.set.pending') {
        const current = this.rdmSetPending[key];
        if (current?.requestId === payload.request_id) return;
        // Link can answer before the POST that started the change returns (the result comes
        // through the job room): a late "pending" for a finished change must not undo it.
        if (payload.request_id && this.rdmSetResults[key]?.request_id === payload.request_id) return;
        if (current?.timer) clearTimeout(current.timer);
        delete this.rdmSetResults[key];
        const requestId = payload.request_id;
        this.rdmSetPending[key] = {
          ...payload,
          requestId,
          timer: setTimeout(() => {
            if (this.rdmSetPending[key]?.requestId === requestId) {
              delete this.rdmSetPending[key];
              this.rdmSetResults[key] = { ...payload, ok: false, error: 'timeout' };
            }
          }, RDM_SET_WAIT_MS),
        };
        return;
      }
      if (event?.type !== 'lighting.rdm.set.result') return;
      const current = this.rdmSetPending[key];
      if (current?.timer) clearTimeout(current.timer);
      delete this.rdmSetPending[key];
      this.rdmSetResults[key] = payload;
    },
    async loadIdentify(jobId) {
      const { data } = await api.get(`/jobs/${jobId}/lighting/identify`);
      this.identify[String(jobId)] = data || { active: false };
    },
    // Flash one fixture. Returns the API's error text ('' when Link was asked) so the caller can
    // offer to set the mode's identify channel when that is what is missing.
    async startIdentify(jobId, { utilityId, fixtureId, minutes = 10, artnetBase = 1 }) {
      const key = String(jobId);
      this.identifyErrors[key] = '';
      try {
        await api.post(`/jobs/${key}/lighting/identify`, {
          utility_id: utilityId,
          fixture_id: fixtureId,
          minutes,
          artnet_base: artnetBase,
        });
        return '';
      } catch (err) {
        this.identifyErrors[key] = apiErrorText(err);
        return this.identifyErrors[key];
      }
    },
    async stopIdentify(jobId, utilityId) {
      const key = String(jobId);
      this.identifyErrors[key] = '';
      try {
        await api.post(`/jobs/${key}/lighting/identify/stop`, { utility_id: utilityId });
      } catch (err) {
        this.identifyErrors[key] = apiErrorText(err);
      }
    },
    setIdentifyArmed(jobId, on) {
      this.identifyArmed[String(jobId)] = !!on;
    },
    // Start or renew the live DMX monitor for these universes; Link stops a universe 30 s after
    // the last renewal, so the view renews while it is open.
    // `watcher` names the open view (newMonitorWatcher()), so its stop leaves alone the universes
    // another view still watches.
    async watchMonitor(jobId, { utilityId, universes, artnetBase = 1, rate = null, watcher = null }) {
      const key = String(jobId);
      this.monitorErrors[key] = '';
      try {
        await api.post(`/jobs/${key}/lighting/monitor`, {
          utility_id: utilityId,
          universes,
          artnet_base: artnetBase,
          ...(rate ? { rate } : {}),
          ...(watcher ? { watcher } : {}),
        });
        return '';
      } catch (err) {
        this.monitorErrors[key] = apiErrorText(err);
        return this.monitorErrors[key];
      }
    },
    async stopMonitor(jobId, utilityId, universes = [], watcher = null) {
      try {
        await api.post(`/jobs/${jobId}/lighting/monitor/stop`, {
          utility_id: utilityId,
          universes,
          ...(watcher ? { watcher } : {}),
        });
      } catch {
        /* Link stops by itself when nobody renews */
      }
    },
    // Live DMX reaches only the sockets that follow it (the server's DMX room): a view that shows
    // it calls followMonitor() while open and unfollowMonitor() when it goes. The page that owns
    // the job socket hands over its `send` and calls monitorOpened() on (re)connect.
    setMonitorSender(send) {
      this._monitorSend = send;
      this.monitorOpened();
    },
    monitorOpened() {
      if (this.monitorFollowers > 0) this._monitorSend?.({ type: 'lighting.monitor.follow', payload: {} });
    },
    followMonitor() {
      this.monitorFollowers += 1;
      if (this.monitorFollowers > 1) return;
      this.monitorOpened();
      this._followTimer = setInterval(() => this.monitorOpened(), FOLLOW_AGAIN_MS);
    },
    unfollowMonitor() {
      this.monitorFollowers = Math.max(0, this.monitorFollowers - 1);
      if (this.monitorFollowers > 0) return;
      clearInterval(this._followTimer);
      this._monitorSend?.({ type: 'lighting.monitor.unfollow', payload: {} });
    },
    async loadConsole(jobId) {
      const { data } = await api.get(`/jobs/${jobId}/lighting/console`);
      this.consoles[String(jobId)] = data;
    },
    // `lighting.console.status` from the job room.
    applyConsole(event, jobId) {
      if (event?.type === 'lighting.console.status') this.consoles[String(jobId)] = event.payload || { online: false };
    },
    // `lighting.monitor.frame`: the whole universe (`levels`) or the changed channels (`changes`,
    // [channel, value] with channels from 1).
    applyMonitor(event, jobId) {
      const key = String(jobId);
      const p = event?.payload;
      if (!key || event?.type !== 'lighting.monitor.frame' || !p?.universe) return;
      const byUniverse = this.monitor[key] || (this.monitor[key] = {});
      const current = byUniverse[p.universe];
      let levels;
      if (Array.isArray(p.levels)) {
        levels = p.levels.slice(0, 512);
        while (levels.length < 512) levels.push(0);
      } else if (current && Array.isArray(p.changes)) {
        levels = current.levels.slice();
        for (const [channel, value] of p.changes) {
          if (channel >= 1 && channel <= 512) levels[channel - 1] = value;
        }
      } else {
        return; // changes without a whole frame to apply them to: wait for the next keyframe
      }
      byUniverse[p.universe] = { levels, sources: p.sources || [], fight: !!p.fight, at: Date.now() };
    },
    // `lighting.identify.status` from the job room.
    applyIdentify(event, fallbackJobId = null) {
      const key = String(fallbackJobId ?? '');
      if (!key || event?.type !== 'lighting.identify.status') return;
      this.identify[key] = event.payload || { active: false };
    },
    stopRdm(key) {
      const pending = this.rdmPending[key];
      if (pending?.timer) clearTimeout(pending.timer);
      delete this.rdmPending[key];
    },
    apply(event, fallbackJobId = null) {
      if (event?.type !== 'lighting.network.result') return;
      const key = String(fallbackJobId ?? '');
      if (!key) return;
      this.reports[key] = event.payload || {};
      // Any report for the job ends this browser's wait: it is the newest view of the network,
      // whoever asked for it.
      this.stop(key);
      this.errors[key] = '';
    },
    stop(key) {
      const pending = this.pending[key];
      if (pending?.timer) clearTimeout(pending.timer);
      delete this.pending[key];
    },
  },
});
