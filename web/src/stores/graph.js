import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import { applyGraphEvent, isRevisionConflict, threeWayMerge } from '@/utils/graph';
import {
  deviceCreateBody,
  deviceForm,
  deviceTypeFromCategory,
  fillFormFromSpecs,
  isVirtual,
  POWERED_AUDIO_TYPES,
  signalForType,
} from '@/utils/workspace';

const base = (jobId) => `/jobs/${jobId}/graph`;

// The same graph store backs both jobs and venues (venues-as-template-jobs). When the scope is a
// venue we point at the venue graph routes instead of the job ones; callers keep passing the id,
// but the URL is derived from the active scope so a job never leaks into a venue request.
function baseFor(store, id) {
  return store.scopeKind === 'venue' ? store.graphBase : base(id);
}

// Writes to one device or edge go out one at a time, in order. Without this, two quick edits of the
// same field (two taps on rotate, say) were both sent against the same `expected_revision`: the
// second got a 409, and since the server now held *our own* first value, the merge saw both sides
// change the field and treated it as a clash with another editor (the edit was dropped or the
// conflict dialog opened). Queued, the second write starts after the first has landed and takes
// that row (its new revision) as its base, so only a real co-editor's change can conflict.
// Keyed by entity id (UUIDs, unique across jobs and venues). A failed write does not block the next.
const writeQueues = new Map();
function queueWrite(key, run) {
  const before = writeQueues.get(key);
  const mine = (before ? before.catch(() => {}) : Promise.resolve()).then(() => run(Boolean(before)));
  writeQueues.set(key, mine);
  const done = () => {
    if (writeQueues.get(key) === mine) writeQueues.delete(key);
  };
  mine.then(done, done);
  return mine;
}

export const useGraphStore = defineStore('graph', {
  state: () => ({
    jobId: null,
    // Active scope for the incremental graph routes: a job or a venue. A venue rig reuses the
    // job graph editing UX, so the same store serves both; `scopeKind`/`scopeId` pick the prefix.
    scopeKind: 'job',
    scopeId: null,
    devices: [],
    edges: [],
    // the answer of this client's last plot-item place (see placeItem), or null
    lastPlaced: null,
    selectedDeviceId: null,
    mode: 'canvas',
    conflict: null,
    netboxAlert: null,
    issues: [],
    effective: {},
    loads: { L1: 0, L2: 0, L3: 0, imbalance_pct: 0 },
    loading: false,
    error: null,
    // Coalesced refetch timer for semantic list/channel/device realtime events (see scheduleGraphRefetch).
    graphRefetchTimer: null,
  }),
  getters: {
    selectedDevice: (state) => state.devices.find((d) => d.id === state.selectedDeviceId) || null,
    unbooked: (state) =>
      state.devices.filter((d) => d.stockwire_product_id && d.stockwire_booked === false),
    graphBase: (state) =>
      state.scopeKind === 'venue'
        ? `/venues/${state.scopeId}/graph`
        : `/jobs/${state.scopeId}/graph`,
    channelLists: (state) =>
      state.devices.filter((d) => d.kind === 'channel_list').sort((a, b) => a.position - b.position),
    videoLists: (state) =>
      state.devices.filter((d) => d.kind === 'video_list').sort((a, b) => a.position - b.position),
    unplaced: (state) => state.devices.filter((d) => d.canvas_x_cm == null && !isVirtual(d)),
    devicesByDomain: (state) => (domain) => state.devices.filter((d) => d.domain === domain),
  },
  actions: {
    setScope(kind, id) {
      this.scopeKind = kind;
      this.scopeId = id;
    },
    async fetchGraph(id, kind = 'job') {
      if (this.scopeId !== id || this.scopeKind !== kind) {
        this.devices = [];
        this.edges = [];
        this.issues = [];
        this.lastPlaced = null;
        this.effective = {};
      }
      this.setScope(kind, id);
      this.loading = true;
      this.error = null;
      try {
        const { data } = await api.get(this.graphBase);
        this.devices = data.devices;
        this.edges = data.edges;
      } catch (err) {
        this.error = err.message || 'Failed to load graph';
      } finally {
        this.loading = false;
      }
    },
    applyRealtimeEvent(event) {
      if (!event?.type) return;
      // graph.* events are the spatial/canvas representation: merged into the store directly so
      // the canvas and channel-list editor follow co-editors without a refetch.
      if (event.type.startsWith('graph.')) {
        // A NetBox sync event that flags a conflict (e.g. the IP was deleted or
        // reassigned away from this device) raises a transient alert the UI shows
        // as a warning banner on the affected device.
        if (event.type === 'graph.device.netbox' && event.payload?.status === 'conflict') {
          this.netboxAlert = {
            deviceId: event.payload.device_id,
            jobId: event.payload.job_id,
            message: event.payload.message || 'NetBox IP conflict',
          };
        }
        const next = applyGraphEvent({ devices: this.devices, edges: this.edges }, event);
        this.devices = next.devices;
        this.edges = next.edges;
        return;
      }
      // The legacy + graph APIs also publish semantic list/channel/device events. These carry the
      // patch/console data the channel-list editor and the digital console show; although most paths
      // emit a graph.device.upsert sibling too, routing them here directly keeps the live views
      // following co-editors even when no graph.* sibling is emitted (mirror/backfill paths). The
      // channel-list editor and the console both read from this store (via consoleSignature), so a
      // coalesced refetch is enough to make them update live — the console panel's own 300ms
      // refreshKey hook then re-reads its summary/maps.
      switch (event.type) {
        case 'list.upsert':
        case 'list.delete':
        case 'channel.upsert':
        case 'channel.delete':
        case 'device.upsert':
        case 'device.delete':
          this.scheduleGraphRefetch();
          break;
        default:
          break;
      }
    },
    // Coalesced graph reload triggered by the semantic list/channel/device events above. A bare
    // setTimeout (not a polling interval) so a burst of co-editor writes collapses into one fetch.
    scheduleGraphRefetch() {
      if (this.graphRefetchTimer != null) return;
      this.graphRefetchTimer = setTimeout(() => {
        this.graphRefetchTimer = null;
        if (this.scopeId != null) this.fetchGraph(this.scopeId, this.scopeKind);
      }, 300);
    },
    async createDevice(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/devices`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    // Make a plot item with its template channels in one request (issue #323): `body` is the
    // place endpoint's (element, list_id, channels, template). Empty channels of the list are taken
    // over, the rest are added. Returns the element node. The channels (and a new list) come back
    // as realtime events; the graph is also re-read here so this client never waits on them.
    async placeItem(jobId, body) {
      const root = this.scopeKind === 'venue' ? this.graphBase.replace(/\/graph$/, '') : `/jobs/${jobId}`;
      const { data } = await api.post(`${root}/plot-items`, body);
      if (data.element) this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data.element });
      await this.fetchGraph(jobId);
      // what this client just placed (list, channel numbers, reused legs), after the graph has the
      // new channels: the workspace offers to ripple-patch them (#333). Local only, never synced.
      // (a job's only: the ripple route has no venue form)
      if (this.scopeKind === 'job') this.lastPlaced = { ...data, at: Date.now() };
      return data.element;
    },
    async createDevices(jobId, payloads) {
      const { data } = await api.post(`${baseFor(this, jobId)}/devices/batch`, payloads);
      data.forEach((payload) => this.applyRealtimeEvent({ type: 'graph.device.upsert', payload }));
      return data;
    },
    // Retries once with a field-level merge when the server row moved on; any
    // field both sides changed is surfaced in `conflict` for the user to settle.
    // A write that waited behind another one (see queueWrite) bases itself on the row as it is now,
    // not on a `baseRow` captured before the earlier write landed.
    async updateDevice(jobId, id, changes, baseRow) {
      const url = `${baseFor(this, jobId)}/devices/${id}`;
      return queueWrite(id, (waited) => {
        const start = (!waited && baseRow) || this.devices.find((d) => d.id === id);
        return this.versionedPatch(url, 'device', { jobId, id }, changes, start, 'graph.device.upsert');
      });
    },
    async updateEdge(jobId, id, changes, baseRow) {
      const url = `${baseFor(this, jobId)}/edges/${id}`;
      return queueWrite(id, (waited) => {
        const start = (!waited && baseRow) || this.edges.find((e) => e.id === id);
        return this.versionedPatch(url, 'edge', { jobId, id }, changes, start, 'graph.edge.upsert');
      });
    },
    async versionedPatch(url, entityType, ids, changes, start, eventType, attempt = 0) {
      try {
        const { data } = await api.patch(url, {
          ...changes,
          expected_revision: start?.revision,
        });
        this.applyRealtimeEvent({ type: eventType, payload: data });
        this.conflict = null;
        return data;
      } catch (error) {
        if (!isRevisionConflict(error)) throw error;
        const current = error.response.data.detail.current;
        this.applyRealtimeEvent({ type: eventType, payload: current });
        const { merged, conflicts } = threeWayMerge(start, changes, current);
        // An empty conflict list means the user's edit did not actually collide with the
        // server's row — it was only an optimistic-concurrency race (typically two rapid
        // field edits on the same device firing before the first response lands). Never open
        // the conflict dialog for that; retry against the latest row instead, bounded so a
        // pathological storm of concurrent editors cannot loop forever.
        if (conflicts.length === 0) {
          if (attempt >= 5) return current;
          return this.versionedPatch(url, entityType, ids, merged, current, eventType, attempt + 1);
        }
        this.conflict = { entityType, ids, base: start, draft: changes, current, conflicts };
        throw error;
      }
    },
    // resolution maps each conflicting field to 'mine' or 'theirs'.
    async resolveConflict(resolution) {
      const conflict = this.conflict;
      if (!conflict) return null;
      const changes = {};
      for (const [field, value] of Object.entries(conflict.draft)) {
        const hit = conflict.conflicts.find((c) => c.field === field);
        if (!hit || resolution[field] === 'mine') changes[field] = value;
      }
      this.conflict = null;
      if (Object.keys(changes).length === 0) return conflict.current;
      const { entityType, ids } = conflict;
      return entityType === 'device'
        ? this.updateDevice(ids.jobId, ids.id, changes, conflict.current)
        : this.updateEdge(ids.jobId, ids.id, changes, conflict.current);
    },
    clearConflict() {
      this.conflict = null;
    },
    // `channels: 'delete'` (a plot item, issue #323) removes the item's channels in the same
    // request, so it is one undo step; the default keeps them in the list, on no item.
    async deleteDevice(jobId, id, { channels = 'keep' } = {}) {
      const row = this.devices.find((d) => d.id === id);
      await api.delete(`${baseFor(this, jobId)}/devices/${id}`, {
        params: { expected_revision: row?.revision, ...(channels === 'delete' ? { channels } : {}) },
      });
      // the channels' delete events reach every client through the socket; re-read here too so
      // this list is right even if our own socket is reconnecting
      if (channels === 'delete') this.fetchGraph(jobId).catch(() => {});
      this.applyRealtimeEvent({
        type: 'graph.device.delete',
        payload: {
          id,
          edge_ids: this.edges
            .filter((e) => e.src_device_id === id || e.dst_device_id === id)
            .map((e) => e.id),
        },
      });
    },
    // `move` (job graphs only) frees a socket another chain or cable holds instead of a 409
    // socket_in_use (issue #263); callers ask first through usePatch().withMove.
    async createEdge(jobId, payload, { force = false, move = false } = {}) {
      const params = move ? { force, move } : { force };
      const { data } = await api.post(`${baseFor(this, jobId)}/edges`, payload, { params });
      this.applyRealtimeEvent({ type: 'graph.edge.upsert', payload: data });
      return data;
    },
    async deleteEdge(jobId, id) {
      const row = this.edges.find((e) => e.id === id);
      await api.delete(`${baseFor(this, jobId)}/edges/${id}`, {
        params: { expected_revision: row?.revision },
      });
      this.applyRealtimeEvent({ type: 'graph.edge.delete', payload: { id } });
    },
    // Phase D convenience: put two Dante / network devices on a shared Dante network. If
    // `networkDeviceId` is given the endpoints are wired to that switch; otherwise a `network`
    // switch node is auto-inserted and both endpoints are linked through it. The server returns the
    // (possibly new) switch device plus the two `data` edges; both are applied as realtime events so
    // co-editors follow without a refetch.
    async joinDanteNetwork(jobId, { aDeviceId, bDeviceId, networkDeviceId = null, name = null }) {
      const { data } = await api.post(`${baseFor(this, jobId)}/network-join`, {
        a_device_id: aDeviceId,
        b_device_id: bDeviceId,
        network_device_id: networkDeviceId,
        name,
      });
      if (data.device) {
        this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data.device });
      }
      (data.edges || []).forEach((edge) =>
        this.applyRealtimeEvent({ type: 'graph.edge.upsert', payload: edge }),
      );
      return data;
    },
    // Phase D/E follow-up: one-click quick-connect of a stagebox over dSnake/Dante. The default
    // target is the console/mixer, but `targetId` may name another stagebox (a digital-transport
    // cascade, e.g. an AR84 into an AR2412's dSnake expansion port). The server picks the stagebox
    // network out port and the target network in port and creates a `data` edge, which is what makes
    // the stagebox appear in the console soft patch (the §2 walk).
    async connectStagebox(jobId, stageboxId, options = {}) {
      const { data } = await api.post(`${baseFor(this, jobId)}/connect-stagebox`, {
        stagebox_id: stageboxId,
        ...(options.stageboxPort ? { stagebox_port: options.stageboxPort } : {}),
        ...(options.targetId ? { target_id: options.targetId } : {}),
        ...(options.targetPort ? { target_port: options.targetPort } : {}),
        // Backwards-compatible alias: older callers pass consolePort for the console target.
        ...(options.consolePort ? { console_port: options.consolePort } : {}),
      });
      this.applyRealtimeEvent({ type: 'graph.edge.upsert', payload: data.edge });
      return data;
    },
    async requestStockwireBooking(jobId, id) {
      const { data } = await api.post(`${baseFor(this, jobId)}/devices/${id}/request-stockwire`);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    // Binds a physical Stockwire inventory asset to this device. The server records the code
    // locally (so the link survives offline) and, when the integration is enabled, resolves
    // tag/serial/description. The returned device is applied as a realtime upsert event.
    async bindStockwireAsset(jobId, id, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/devices/${id}/bind-asset`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async unbindStockwireAsset(jobId, id) {
      const device = this.devices.find((item) => item.id === id);
      const { data } = await api.delete(`${baseFor(this, jobId)}/devices/${id}/asset-binding`, {
        params: { expected_revision: device?.revision },
      });
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async trace(jobId, id, direction, signal) {
      const { data } = await api.get(`${baseFor(this, jobId)}/devices/${id}/trace`, {
        params: { direction, signal },
      });
      return data;
    },
    async refreshChecks(jobId) {
      const [issues, loads] = await Promise.all([
        api.get(`${baseFor(this, jobId)}/validate`),
        api.get(`${baseFor(this, jobId)}/power-load`),
      ]);
      this.issues = issues.data;
      this.loads = loads.data;
    },
    // "Update from Stockwire": the server fills only EMPTY size / weight / power on this scope's
    // Stockwire devices and publishes each changed one as graph.device.upsert, which the socket
    // applies to this store (and to other editors). No local patching needed here.
    async fillStockwireSpecs(jobId) {
      const { data } = await api.post(`${baseFor(this, jobId)}/stockwire-specs`);
      return data;
    },
    async backfill(jobId) {
      const { data } = await api.post(`${baseFor(this, jobId)}/backfill`);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async createList(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/lists`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async createChannels(jobId, listId, payloads) {
      const { data } = await api.post(`${baseFor(this, jobId)}/lists/${listId}/channels/batch`, payloads);
      data.forEach((payload) => this.applyRealtimeEvent({ type: 'graph.device.upsert', payload }));
      return data;
    },
    async createOutputs(jobId, listId, payloads) {
      const { data } = await api.post(`${baseFor(this, jobId)}/lists/${listId}/outputs/batch`, payloads);
      data.forEach((payload) => this.applyRealtimeEvent({ type: 'graph.device.upsert', payload }));
      return data;
    },
    async createOutput(jobId, listId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/lists/${listId}/outputs`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    // The same chain on many channels at once (bulk add patched into one device): the chains are
    // written one by one, then the graph is fetched once instead of after every chain.
    async setChannelChains(jobId, channelIds, steps) {
      for (const id of channelIds) {
        await api.put(`${baseFor(this, jobId)}/channels/${id}/chain`, { steps });
      }
      await this.fetchGraph(this.scopeId, this.scopeKind);
    },
    // `move` (issue #263): free sockets another channel / bus / cable holds instead of the 409
    // `socket_in_use`; the chain editors retry with it after the user agreed (usePatch.withMove).
    async replaceChain(jobId, kind, nodeId, steps, { move = false } = {}) {
      const route =
        {
          output: 'outputs',
          universe: 'universes',
          video_input: 'video-inputs',
          video_output: 'video-outputs',
        }[kind] || 'channels';
      const url = `${baseFor(this, jobId)}/${route}/${nodeId}/chain`;
      const { data } = await api.put(url, { steps }, move ? { params: { move: true } } : undefined);
      // the server synced; refetch so devices created for the chain and edge changes all arrive
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async createVideoList(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/video-lists`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    // kind is 'inputs' or 'outputs'
    async createVideoRows(jobId, listId, kind, payloads) {
      const { data } = await api.post(`${baseFor(this, jobId)}/video-lists/${listId}/${kind}/batch`, payloads);
      data.forEach((payload) => this.applyRealtimeEvent({ type: 'graph.device.upsert', payload }));
      return data;
    },
    async fillVideoFromSwitcher(jobId, listId) {
      const { data } = await api.post(`${baseFor(this, jobId)}/video-lists/${listId}/fill-from-switcher`);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async fetchRiggingSummary(jobId) {
      const { data } = await api.get(`${baseFor(this, jobId)}/rigging/summary`);
      return data;
    },
    async createRiggingPoint(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/rigging-points`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async createPowerNode(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/power-nodes`, payload);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    // The source node for a venue outlet (its power group, or the outlet alone), made on first use.
    async outletSource(jobId, outletId) {
      const { data } = await api.post(`${baseFor(this, jobId)}/venue-power/outlets/${outletId}/source`);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async movePowerNode(jobId, nodeId, payload) {
      await api.put(`${baseFor(this, jobId)}/power-nodes/${nodeId}/parent`, payload);
      await this.fetchGraph(this.scopeId, this.scopeKind);
    },
    async insertExtension(jobId, nodeId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/power-nodes/${nodeId}/extension`, payload);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async addPowerFeed(jobId, nodeId, payload) {
      await api.post(`${baseFor(this, jobId)}/power-nodes/${nodeId}/feeds`, payload);
      await this.fetchGraph(this.scopeId, this.scopeKind);
    },
    async assignLoad(jobId, nodeId, payload) {
      const { data } = await api.put(`${baseFor(this, jobId)}/loads/${nodeId}`, payload);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    // A device made from a Stockwire product: its connectors, power inlet, weight and power come
    // from /stockwire/products/{id}/device-specs (a product without specs still makes a device).
    async createDeviceFromProduct(jobId, product) {
      let specs = {};
      if (product.id) {
        try {
          specs = (await api.get(`/stockwire/products/${product.id}/device-specs`)).data;
        } catch {
          specs = {};
        }
      }
      const form = deviceForm(null);
      form.device_type = deviceTypeFromCategory(product.category, product.name);
      fillFormFromSpecs(form, product, specs);
      // Passive source gear (microphones, mic stands, DIs, instruments) takes no power by default.
      // An explicit product spec (e.g. a powered speaker) still wins over this default.
      if (
        !form.power_inlet &&
        signalForType(form.device_type) === 'audio' &&
        !POWERED_AUDIO_TYPES.has(form.device_type)
      ) {
        form.power_inlet = 'none';
      }
      form.name = form.name || product.name;
      return this.createAudioDevice(jobId, deviceCreateBody(form));
    },
    async createAudioDevice(jobId, body) {
      const { data } = await api.post(`${baseFor(this, jobId)}/audio-devices`, body);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async createFixture(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/fixtures`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async createFixturesBulk(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/fixtures/bulk`, payload);
      data.forEach((node) => this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: node }));
      return data;
    },
    async createUniverse(jobId, payload) {
      const { data } = await api.post(`${baseFor(this, jobId)}/universes`, payload);
      this.applyRealtimeEvent({ type: 'graph.device.upsert', payload: data });
      return data;
    },
    async setUniverseSource(jobId, universeId, deviceId, port) {
      await api.put(`${baseFor(this, jobId)}/universes/${universeId}/source`, { device_id: deviceId, port });
      await this.fetchGraph(this.scopeId, this.scopeKind);
    },
    async importFixtures(jobId, file) {
      const form = new FormData();
      form.append('file', file);
      const { data } = await api.post(`/jobs/${jobId}/fixtures/import`, form);
      await this.fetchGraph(this.scopeId, this.scopeKind);
      return data;
    },
    async fetchEffective(jobId) {
      const { data } = await api.get(`${baseFor(this, jobId)}/effective`);
      this.effective = data;
    },
    async exportPlugins(jobId) {
      const { data } = await api.get(`${baseFor(this, jobId)}/export-plugins`);
      return data;
    },
    async exportList(jobId, listId, plugin) {
      const response = await api.get(`${baseFor(this, jobId)}/lists/${listId}/export`, {
        params: { plugin },
        responseType: 'blob',
      });
      const match = /filename="([^"]+)"/.exec(response.headers['content-disposition'] || '');
      return { blob: response.data, filename: match ? match[1] : `${plugin}.bin` };
    },
    // Imported base scenes (Qu .DAT / Mixing Station .msz) are stored per channel list.
    async listBaseFiles(listId) {
      const { data } = await api.get(`${this.graphBase}/lists/${listId}/base-files`);
      return data;
    },
    async uploadBaseFile(listId, kind, file) {
      const body = new FormData();
      body.append('file', file);
      const { data } = await api.post(
        `${this.graphBase}/lists/${listId}/base-files/${kind}`,
        body,
      );
      return data;
    },
    async deleteBaseFile(listId, kind) {
      await api.delete(`${this.graphBase}/lists/${listId}/base-files/${kind}`);
    },
    // Wireless Workbench import, moved here so it can be started from the job-level
    // Import dropdown for any channel list.
    async parseWwb(listId, file) {
      const body = new FormData();
      body.append('file', file);
      const { data } = await api.post(
        `${this.graphBase}/lists/${listId}/wireless-workbench/parse`,
        body,
      );
      return data;
    },
    async importWwb(listId, file, mapping) {
      const body = new FormData();
      body.append('file', file);
      body.append('mapping', JSON.stringify(mapping));
      const { data } = await api.post(
        `${this.graphBase}/lists/${listId}/wireless-workbench/import`,
        body,
      );
      return data;
    },
    setMode(mode) {
      this.mode = ['list', 'lists', 'devices', 'lights', 'video', 'power'].includes(mode) ? mode : 'canvas';
    },
  },
});
