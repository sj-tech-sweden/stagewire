<template>
  <!-- Standalone page: it is routed outside MainLayout, so it must supply its own QLayout
       (Quasar requires q-page to be a deep child of q-layout). -->
  <q-layout view="lHh Lpr lff">
    <q-page-container>
      <q-page
        class="bg-grey-10 text-white q-pa-sm"
        :data-socket="live ? 'open' : 'closed'"
      >
        <!-- The crew view is deliberately stripped of chrome: no nav, no edit tools. -->
        <OfflineBanner class="q-mb-sm" />
        <div
          v-if="error"
          class="q-pa-lg text-center"
          data-testid="share-error"
        >
          <q-icon
            name="link_off"
            size="3rem"
            color="grey-6"
          />
          <div class="text-h6 q-mt-sm">
            {{ jobGone ? t('live.jobDeleted') : t('workspace.share.invalidOrExpired') }}
          </div>
        </div>

        <template v-else-if="loaded">
          <div class="row items-center q-px-sm q-py-xs">
            <div class="col">
              <div class="text-subtitle1 text-weight-medium ellipsis">
                {{ job.title }}
              </div>
              <div class="text-caption text-grey-5">
                <q-icon
                  name="visibility"
                  size="1rem"
                  class="q-mr-xs"
                />
                {{
                  canBindAssets
                    ? t('workspace.share.assetAssignmentEnabled')
                    : t('workspace.share.readOnly')
                }}
              </div>
            </div>
            <q-chip
              dense
              size="sm"
              :color="live ? 'positive' : 'grey-7'"
              :icon="live ? 'wifi' : 'wifi_off'"
              :label="live ? t('workspace.share.live') : t('workspace.share.offline')"
              data-testid="share-live"
            />
          </div>

          <!-- Next mic switch: who takes over which mic in the next song, so the crew can hand
               mics over before the cue. Only the running and next song are ever sent here. -->
          <q-card
            v-for="entry in micSwitch"
            :key="entry.list_id"
            flat
            bordered
            class="bg-grey-9 text-white q-mb-sm"
            :data-testid="`share-mic-switch-${entry.list_id}`"
          >
            <q-card-section class="q-pa-sm">
              <div class="text-caption text-grey-5">
                {{ entry.list_name }}
                <span v-if="entry.now"> · {{ t('workspace.share.micNow', { title: entry.now.title }) }}</span>
              </div>
              <div
                v-if="entry.next"
                class="text-subtitle2"
              >
                {{
                  entry.now
                    ? t('workspace.share.micAfter', { title: entry.next.title })
                    : t('workspace.share.micStart', { title: entry.next.title })
                }}
              </div>
              <div
                v-if="entry.next && !entry.changes.length"
                class="text-caption text-grey-5"
                data-testid="share-mic-switch-none"
              >
                {{ entry.now ? t('workspace.share.micNoChangeAfter') : t('workspace.share.micNoChange') }}
              </div>
              <div
                v-for="change in entry.changes"
                :key="change.number"
                class="text-body1 q-mt-xs"
                :data-testid="`share-mic-change-${change.number}`"
              >
                <q-icon
                  name="mic"
                  size="xs"
                  class="q-mr-xs"
                />
                <strong>{{ change.label }}</strong>:
                <span v-if="change.from">{{ change.from }} → </span>
                <strong>{{ change.to }}</strong>
              </div>
            </q-card-section>
          </q-card>

          <q-tabs
            v-model="tab"
            dense
            align="center"
            class="text-grey-4 bg-grey-9 rounded-borders q-mb-sm"
          >
            <q-tab
              name="list"
              icon="list"
              :label="t('workspace.share.list')"
            />
            <q-tab
              name="map"
              icon="map"
              :label="t('workspace.share.map')"
              data-testid="share-tab-map"
            />
            <q-tab
              v-if="crewSheets.sound?.length"
              name="sound"
              icon="graphic_eq"
              :label="t('workspace.share.tabSound')"
              data-testid="share-tab-sound"
            />
            <q-tab
              v-if="crewSheets.lights?.length"
              name="lights"
              icon="lightbulb"
              :label="t('workspace.share.tabLights')"
              data-testid="share-tab-lights"
            />
            <q-tab
              v-if="crewSheets.video?.lists?.length"
              name="video"
              icon="videocam"
              :label="t('workspace.share.tabVideo')"
              data-testid="share-tab-video"
            />
            <q-tab
              name="scan"
              icon="qr_code_scanner"
              :label="t('workspace.scan.openScan')"
              data-testid="share-tab-scan"
            />
            <q-tab
              name="patch"
              icon="cable"
              :label="t('workspace.share.patch')"
              data-testid="share-tab-patch"
            />
          </q-tabs>

          <q-tab-panels
            v-model="tab"
            animated
          >
            <!-- List / search view: browse devices and expand one for its day-of-show detail. -->
            <q-tab-panel
              name="list"
              class="q-pa-none"
            >
              <q-input
                v-if="!boxDevice"
                v-model="search"
                dense
                outlined
                dark
                color="primary"
                :placeholder="t('workspace.share.searchDevices')"
                class="q-mx-sm q-mb-sm"
                data-testid="share-search"
              >
                <template #prepend>
                  <q-icon name="search" />
                </template>
              </q-input>

              <!-- A box's QR label (issue #335) opens the view on that box alone. -->
              <q-banner
                v-if="boxDevice"
                dense
                class="bg-grey-9 text-white q-mx-sm q-mb-sm rounded-borders"
                data-testid="share-box-filter"
              >
                <template #avatar>
                  <q-icon
                    name="qr_code_2"
                    color="primary"
                  />
                </template>
                {{ t('workspace.share.boxFilter', { name: boxDevice.name }) }}
                <template #action>
                  <q-btn
                    flat
                    dense
                    no-caps
                    color="primary"
                    :label="t('workspace.share.showAll')"
                    data-testid="share-box-show-all"
                    @click="showAll"
                  />
                </template>
              </q-banner>

              <q-list
                separator
                data-testid="share-device-list"
              >
                <q-expansion-item
                  v-for="device in filteredDevices"
                  :key="device.id"
                  group="devices"
                  :default-opened="device.id === boxDevice?.id"
                  dense
                  :label="device.name"
                  :data-testid="`share-device-${device.id}`"
                >
                  <template #header>
                    <q-item-section avatar>
                      <q-chip
                        dense
                        size="sm"
                        color="primary"
                        text-color="white"
                        class="text-capitalize"
                      >
                        {{ device.domain }}
                      </q-chip>
                    </q-item-section>
                    <q-item-section>{{ device.name }}</q-item-section>
                    <q-item-section side>
                      <q-btn
                        flat
                        round
                        dense
                        icon="open_in_new"
                        :aria-label="t('workspace.openDevice')"
                        :data-testid="`share-device-inspect-${device.id}`"
                        @click.stop="inspectId = device.id"
                      />
                    </q-item-section>
                  </template>

                  <div class="q-pa-sm bg-grey-9">
                    <DeviceShareDetail
                      :device="device"
                      :devices="devices"
                      :edges="edges"
                      @inspect="inspectId = device.id"
                    />
                  </div>
                </q-expansion-item>
                <div
                  v-if="!filteredDevices.length"
                  class="text-grey-5 q-pa-md text-center"
                >
                  {{ t('workspace.share.noDevices') }}
                </div>
              </q-list>
            </q-tab-panel>

            <!-- Stage-map view: tap a placed device to inspect it. -->
            <q-tab-panel
              name="map"
              class="q-pa-none"
            >
              <div
                v-if="mapDevices.length"
                class="q-pa-sm"
              >
                <div
                  data-testid="share-stage-map"
                  class="full-width"
                >
                  <!-- The editor's canvas in viewport mode: fitted to everything on the plot, with
                       drag / pinch / wheel to move around and a fit button. Cables are the routed
                       ones (cableways, audience detour, waypoints), not straight signal lines. -->
                  <WorkspaceCanvas
                    :devices="mapDevices"
                    :edges="edges"
                    :anchors="cableAnchors"
                    :device-hints="deviceHints"
                    :frame="frame"
                    :cables="cableRows"
                    :cableways="cablePlan.cableways"
                    :selected-id="mapSelectedId"
                    :device-scale="1"
                    :show-links="false"
                    readonly
                    viewport
                    @select="onMapSelect"
                  />
                </div>

                <div
                  v-if="selectedPlaced"
                  class="bg-grey-9 text-white q-mt-sm rounded-borders"
                  data-testid="share-map-detail"
                >
                  <DeviceInspector
                    readonly
                    :job-id="jobId"
                    :device="selectedPlaced"
                    :graph-data="shareGraph"
                    :share-token="token"
                    :can-bind-assets="canBindAssets"
                    @asset-bound="updateSharedDevice"
                    @select="(id) => { selectedId = id; tab = 'patch'; }"
                  />
                </div>
              </div>
              <div
                v-else
                class="text-grey-5 q-pa-md text-center"
              >
                {{ t('workspace.share.noDevices') }}
              </div>
            </q-tab-panel>

            <!-- Scan view: multi-input capture (camera QR/barcode, NFC, keyboard wedge). A match
             opens its read-only inspector instead of changing any device data. -->
            <q-tab-panel
              name="scan"
              class="q-pa-sm"
            >
              <ScanCapture
                :active="tab === 'scan' && !inspectId"
                data-testid="share-scan"
                @captured="onScanned"
              />
              <q-banner
                v-if="lastScan"
                class="rounded-borders q-mt-md"
                :class="
                  matchedDevice
                    ? 'bg-positive text-white'
                    : matchedDevices.length > 1
                      ? 'bg-info text-white'
                      : 'bg-warning text-dark'
                "
                data-testid="share-scan-result"
              >
                <template #avatar>
                  <q-icon
                    :name="
                      matchedDevice
                        ? 'check_circle'
                        : matchedDevices.length > 1
                          ? 'groups'
                          : 'warning'
                    "
                  />
                </template>
                <div class="text-caption text-grey-5">
                  {{ t('workspace.scan.scanned') }}
                </div>
                <div class="text-body2">
                  {{ lastScan }}
                </div>
                <div
                  v-if="matchedDevice"
                  class="text-caption"
                >
                  {{ t('workspace.scan.matched', { name: matchedDevice.name }) }}
                </div>
                <div
                  v-else-if="matchedDevices.length > 1"
                  class="text-caption"
                >
                  {{ t('workspace.scan.multipleMatches', { count: matchedDevices.length }) }}
                </div>
                <div
                  v-else
                  class="text-caption"
                >
                  {{ t('workspace.scan.noMatch') }}
                </div>
              </q-banner>
              <q-list
                v-if="!matchedDevice && matchedDevices.length > 1"
                separator
                class="q-mt-sm"
                data-testid="share-scan-candidates"
              >
                <q-item
                  v-for="device in matchedDevices"
                  :key="device.id"
                  v-ripple
                  clickable
                  :data-testid="`scan-match-${device.id}`"
                  @click="selectScannedDevice(device)"
                >
                  <q-item-section>
                    <q-item-label>{{ device.name }}</q-item-label>
                    <q-item-label caption>
                      {{ scanCandidateDetails(device) }}
                    </q-item-label>
                  </q-item-section>
                  <q-item-section side>
                    <q-icon name="chevron_right" />
                  </q-item-section>
                </q-item>
              </q-list>
            </q-tab-panel>
            <q-tab-panel
              v-for="section in ['sound', 'lights', 'video']"
              :key="section"
              :name="section"
              class="q-pa-sm bg-grey-10 text-white"
            >
              <CrewSheets
                :section="section"
                :sheets="crewSheets"
                :mic-plan="micPlan"
                :mic-plan-loaded="micPlanLoaded"
                :mic-switch="micSwitch"
              />
            </q-tab-panel>
            <!-- Patch-list view: the full multi-domain patch table, read-only. Tapping a
             device name selects it (and opens its inspector below) so a crew member can
             trace a channel's cable flow without editing anything. -->
            <q-tab-panel
              name="patch"
              class="q-pa-sm"
            >
              <MultiDomainPatchDrawer
                readonly
                :graph="patchGraph"
                :update-edge="noopEdge"
                :delete-edge="noopEdge"
              />
              <div
                v-if="selected"
                class="bg-grey-9 text-white q-mt-sm rounded-borders"
                data-testid="share-patch-detail"
              >
                <DeviceInspector
                  readonly
                  :job-id="jobId"
                  :device="selected"
                  :graph-data="shareGraph"
                  :share-token="token"
                  :can-bind-assets="canBindAssets"
                  @asset-bound="updateSharedDevice"
                  @select="(id) => { selectedId = id; tab = 'patch'; }"
                />
              </div>
            </q-tab-panel>
          </q-tab-panels>

          <!-- Opening a device from the list shows its full read-only inspector (trace, source, ports),
           the same one the map and patch tabs use. Selecting a related device (e.g. a channel in a
           mixer) swaps the dialog to that device. -->
          <q-dialog
            :model-value="Boolean(inspectId)"
            position="right"
            @update:model-value="(v) => !v && (inspectId = null)"
          >
            <q-card style="width: 380px; max-width: 92vw; max-height: 90vh; overflow: auto">
              <DeviceInspector
                v-if="inspectDevice"
                readonly
                :job-id="jobId"
                :device="inspectDevice"
                :graph-data="shareGraph"
                :share-token="token"
                :can-bind-assets="canBindAssets"
                @asset-bound="updateSharedDevice"
                @select="(id) => (inspectId = id)"
              />
            </q-card>
          </q-dialog>
        </template>

        <div
          v-else
          class="q-pa-lg text-center"
        >
          <q-spinner
            color="primary"
            size="2rem"
          />
        </div>
      </q-page>
    </q-page-container>
  </q-layout>
</template>

<script setup>
import axios from 'axios';
import { computed, onBeforeUnmount, reactive, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute, useRouter } from 'vue-router';
import { getApiBaseUrl } from '@/utils/runtime-config';
import {
  cableAnchorsFor,
  deviceHintsFor,
  drawnIdOf,
  isGear,
  isPlotElement,
  linkedDeviceIdOf,
  plotDevicesFor,
} from '@/utils/workspace';
import { frameFromJob } from '@/utils/plotFrame';
import { emptyCablePlan } from '@/utils/cables';
import { labelDeviceId } from '@/utils/labels';
import { buildCableRowsFromGraph } from '@/utils/graphViews';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import DeviceInspector from '@/components/DeviceInspector.vue';
import DeviceShareDetail from '@/components/DeviceShareDetail.vue';
import CrewSheets from '@/components/CrewSheets.vue';
import ScanCapture from '@/components/ScanCapture.vue';
import MultiDomainPatchDrawer from '@/components/MultiDomainPatchDrawer.vue';
import { useJobSocket } from '@/composables/useJobSocket';
import { useMixerLevelsStore } from '@/stores/mixerLevels';
import { useThemeStore } from '@/stores/theme';
import { applyLocale } from '@/i18n';
import { useOfflineStore } from '@/stores/offline';
import { attachOfflineCache, noteJobOpened } from '@/utils/offline/cache';
import OfflineBanner from '@/components/offline/OfflineBanner.vue';

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const offline = useOfflineStore();

// A separate client (no auth interceptors) so a bad/expired token shows a friendly
// message here instead of the app's global "redirect to login" 401 handler.
const shareApi = axios.create({ baseURL: `${getApiBaseUrl()}/api/v1` });
// Offline show-day reading (issue #380): the crew view keeps a copy too, also with nobody signed
// in on the device (crew tablets). It is stored under the job with the link's token in each key,
// so only that link opens it; it goes when the link stops working (401/403/404), on any sign-out,
// and when the job falls out of the keep rules.
attachOfflineCache(shareApi, { scope: 'share', offlineMessage: () => t('offline.noChanges') });

const jobId = route.params.jobId;
const token = route.query.token;

// Live updates: the crew view only holds a view-scoped share token (no user session), so it opens
// the job websocket with that token. The backend admits a `view`-scoped token read-only.
const live = ref(false);
const mixerLevels = useMixerLevelsStore();
const { connect: connectSocket, send: sendSocket } = useJobSocket(
  jobId,
  handleSocketEvent,
  token,
  (status) => {
    live.value = status === 'open';
    if (status === 'open') mixerLevels.opened();
  },
);
mixerLevels.setSender(sendSocket);

// The read-only sound / lights / video sheets (crew-sheets). They are derived server-side from several
// places (lists, channels, soft patch, fixtures, video), so any event touching those refetches the
// payload, debounced so a burst of edits is one request. This is the live-sync path for the sheets.
const crewSheets = ref({});
let sheetsTimer = null;
async function loadSheets() {
  try {
    const { data } = await shareApi.get(`/jobs/${jobId}/crew-sheets`, { params: { token } });
    crewSheets.value = data;
  } catch {
    // keep the last good sheets; the gear views do not depend on them
  }
}
function scheduleSheets() {
  clearTimeout(sheetsTimer);
  sheetsTimer = setTimeout(loadSheets, 400);
}
const SHEET_EVENT = /^(list\.|channel\.|lighting\.|graph\.(device|edge)\.|device\.)/;

// The next mic switch. The job room only announces `micplan.upsert` (ids), never singers or mics,
// so the crew view re-reads this token-scoped endpoint when it hears it.
const micSwitch = ref([]);
let micTimer = null;
async function loadMicSwitch() {
  try {
    const { data } = await shareApi.get(`/jobs/${jobId}/mic-switch`, { params: { token } });
    micSwitch.value = data.lists || [];
  } catch {
    // keep the last good answer; the rest of the crew view does not depend on it
  }
}
function scheduleMicSwitch() {
  clearTimeout(micTimer);
  micTimer = setTimeout(() => {
    loadMicSwitch();
    loadMicPlan();
  }, 200);
}

// The whole accepted plan for the Mic plan tab under Sound. Re-read on the same `micplan.upsert`
// (accept, edit, the running song changing) and when a channel or list changes, since the mic
// labels it shows are the channels' own.
const micPlan = ref([]);
const micPlanLoaded = ref(false);
let planTimer = null;
async function loadMicPlan() {
  try {
    const { data } = await shareApi.get(`/jobs/${jobId}/mic-plan`, { params: { token } });
    micPlan.value = data.lists || [];
  } catch {
    // keep the last good answer; a missing plan is shown as "no plan yet", not as an error page
  } finally {
    micPlanLoaded.value = true;
  }
}
function scheduleMicPlan() {
  clearTimeout(planTimer);
  planTimer = setTimeout(loadMicPlan, 400);
}

// The map frame (venue and stage size, stairs, audience, polygons) comes from the job in
// /mobile-view and was only read once, so a stage resized or an audience redrawn mid-show never
// reached the crew. A `job.update` (or an undo / restore, which can move many things) re-reads that
// token-scoped endpoint rather than merging the event's payload, so the crew view keeps showing
// exactly what its link is allowed to. Debounced: an edit burst is one read.
let viewTimer = null;
let viewWantsGraph = false;
async function reloadView() {
  const withGraph = viewWantsGraph;
  viewWantsGraph = false;
  try {
    const { data } = await shareApi.get(`/jobs/${jobId}/mobile-view`, { params: { token } });
    job.value = data.job;
    if (withGraph) {
      devices.value = data.graph.devices;
      edges.value = data.graph.edges || [];
    }
  } catch {
    // keep what is shown; the next event tries again
  }
}
function scheduleView(withGraph = false) {
  viewWantsGraph = viewWantsGraph || withGraph;
  clearTimeout(viewTimer);
  viewTimer = setTimeout(reloadView, 300);
}

function handleSocketEvent(event) {
  if (!event || !event.type) return;
  if (event.type === 'mixer.levels') {
    // live meters for the crew mic plan (issue #342); only sent to tabs that asked for them
    mixerLevels.apply(event.payload);
    return;
  }
  if (event.type === 'job.delete') {
    jobGone.value = true;
    error.value = true;
    return;
  }
  // stockwire.job.upsert carries the job after a Stockwire refresh, like job.update
  if (event.type === 'job.update' || event.type === 'stockwire.job.upsert') scheduleView();
  if (event.type === 'history.restore') {
    scheduleView(true);
    scheduleSheets();
    scheduleMicPlan();
  }
  if (SHEET_EVENT.test(event.type)) {
    scheduleSheets();
    scheduleMicPlan();
  }
  if (event.type === 'micplan.upsert') scheduleMicSwitch();
  if (event.type === 'graph.device.upsert' || event.type === 'device.upsert') {
    const payload = event.payload;
    const idx = devices.value.findIndex((d) => d.id === payload.id);
    if (idx === -1) devices.value.push(payload);
    else devices.value[idx] = payload;
  } else if (event.type === 'graph.device.delete' || event.type === 'device.delete') {
    const id = typeof event.payload === 'object' && event.payload ? event.payload.id : event.payload;
    devices.value = devices.value.filter((d) => d.id !== id);
    // the cables that went with the device go too (the event names them), so none is left drawn
    // between a device that no longer exists
    const gone = new Set((event.payload && event.payload.edge_ids) || []);
    edges.value = edges.value.filter(
      (edge) => !gone.has(edge.id) && edge.src_device_id !== id && edge.dst_device_id !== id,
    );
  } else if (event.type === 'graph.edge.upsert') {
    const payload = event.payload;
    const idx = edges.value.findIndex((edge) => edge.id === payload.id);
    if (idx === -1) edges.value.push(payload);
    else edges.value[idx] = payload;
  } else if (event.type === 'graph.edge.delete') {
    const id = typeof event.payload === 'object' && event.payload ? event.payload.id : event.payload;
    edges.value = edges.value.filter((edge) => edge.id !== id);
  }
}

function updateSharedDevice(device) {
  const idx = devices.value.findIndex((item) => item.id === device.id);
  if (idx !== -1) devices.value[idx] = device;
}

const loaded = ref(false);
const error = ref(false);
// the job was deleted while the crew had it open (job.delete over the socket): the error state then
// says that, rather than calling a once-good link invalid
const jobGone = ref(false);
const canBindAssets = ref(false);
const job = ref({ title: '' });
const devices = ref([]);
const tab = ref('list');
const search = ref('');
const selectedId = ref(null);
const lastScan = ref('');
const matchedDevice = ref(null);
const matchedDevices = ref([]);
const edges = ref([]);
const shareGraph = computed(() => ({ devices: devices.value, edges: edges.value }));
// The device list offers a quick day-of-show summary (DeviceShareDetail) on expand; a crew member
// can also open the full read-only inspector for any listed device from the list itself.
const inspectId = ref(null);
const inspectDevice = computed(() => devices.value.find((d) => d.id === inspectId.value) || null);

// Only real gear (not channels, buses, channel lists) belongs in the crew list and on the map.
const gear = computed(() => devices.value.filter(isGear));

// `?device=<id>`: the link on a box's QR label shows that box alone (issue #335). An id that is not
// gear in this job (the box was deleted since printing) shows everything, with no banner.
const boxId = ref(typeof route.query.device === 'string' ? route.query.device : null);
const boxDevice = computed(() => (boxId.value ? gear.value.find((d) => d.id === boxId.value) || null : null));
function showAll() {
  boxId.value = null;
  const { device: _device, ...query } = route.query;
  router.replace({ query });
}

const filteredDevices = computed(() => {
  if (boxDevice.value) return [boxDevice.value];
  const q = search.value.trim().toLowerCase();
  if (!q) return gear.value;
  return gear.value.filter((d) =>
    [d.name, d.domain, d.kind].join(' ').toLowerCase().includes(q),
  );
});

// The map draws what the editor's plot draws (gear, plot elements and presets, power nodes), with a
// device that is shown through its element drawn only as that element (utils/workspace.js).
const mapDevices = computed(() => plotDevicesFor(devices.value, edges.value));
const deviceHints = computed(() => deviceHintsFor(devices.value, edges.value));
const cableAnchors = computed(() => cableAnchorsFor(devices.value, edges.value));

const selected = computed(() => devices.value.find((d) => d.id === selectedId.value) || null);
// Only gear that is on the map (placed, or drawn through its element) may open the map-tab
// inspector, so a channel selected from the patch tab never shows an inspector over the map.
const selectedPlaced = computed(() => {
  const d = selected.value;
  if (!d || !isGear(d)) return null;
  const onMap = mapDevices.value.some((m) => m.id === d.id) || cableAnchors.value.some((a) => a.id === d.id);
  return onMap ? d : null;
});
// A tap on a plot element opens the device it stands for; a bare element (a bench, a riser) has
// nothing to inspect and clears the selection.
function onMapSelect(id) {
  const node = devices.value.find((d) => d.id === id);
  selectedId.value = node && isPlotElement(node) ? linkedDeviceIdOf(id, edges.value) : id;
}
// The selection is the device, but a device shown through its element is drawn only as that
// element, so the map highlights the element instead.
const mapSelectedId = computed(() => drawnIdOf(selectedId.value, edges.value));

// Read-only bridge to the multi-domain patch drawer. The drawer expects a graph store
// (edges/devices/issues + selectedId/selectedDeviceId it can mutate on device-link taps),
// but the crew view keeps its graph in plain refs, not the store. This reactive object
// projects those refs into the shape the drawer wants; its selectedId/selectedDeviceId
// setters write back to the crew's selectedId so a tap in the patch table selects the
// device here. Edge edits are rejected by the drawer's readonly guards, but we pass
// no-ops anyway.
const patchGraph = reactive({
  issues: [],
  get edges() {
    return edges.value;
  },
  get devices() {
    return devices.value;
  },
  get selectedId() {
    return selectedId.value;
  },
  set selectedId(v) {
    selectedId.value = v;
  },
  get selectedDeviceId() {
    return selectedId.value;
  },
  set selectedDeviceId(v) {
    selectedId.value = v;
  },
});
const noopEdge = async () => {};

// The same stage frame the editor draws, derived from the job's geometry, so the read-only
// map looks and feels identical to the workspace canvas.
const frame = computed(() => frameFromJob(job.value));

// Routed cables, built exactly as the editor's cable layer and the PDF report build them: from the
// job's cable plan (cableways, manual waypoints, hidden cables) with the audience-area detour. Live
// edits arrive as graph events and `job.update` (which reloads the job and its cable plan).
const cablePlan = computed(() => emptyCablePlan(job.value?.cable_plan));
const cableRows = computed(() => {
  if (!devices.value.length) return [];
  const f = frame.value;
  return buildCableRowsFromGraph({
    devices: devices.value,
    edges: edges.value,
    plan: job.value?.cable_plan,
    audience: f.audience,
    stageOffset: [f.stageX, f.stageY],
  });
});

async function load() {
  if (!token) {
    error.value = true;
    return;
  }
  try {
    const { data } = await shareApi.get(`/jobs/${jobId}/mobile-view`, { params: { token } });
    job.value = data.job;
    devices.value = data.graph.devices;
    edges.value = data.graph.edges || [];
    canBindAssets.value = data.can_bind_assets === true;
    // Apply the link's locale before the view renders so the crew member sees the UI in the
    // language the creator shared it in, not their own browser default.
    if (data.locale) applyLocale(data.locale);
    loaded.value = true;
    if (!offline.active) noteJobOpened(jobId).catch((err) => console.warn('[offline]', err));
    loadSheets();
    loadMicSwitch();
    loadMicPlan();
    // Now that we have a baseline, follow live graph updates (mixer channels/buses, map moves, …).
    connectSocket();
  } catch {
    error.value = true;
  }
}

load();

// A debounced reload must not fire after the crew member has left the page: it would send an
// authenticated request and write to state nobody is looking at.
// The page is styled dark throughout (bg-grey-10 text-white), so its components must run dark too:
// in light mode they drew white panels under the white text (stores/theme setForcedDark). Set in
// setup, before the first paint; released when the page goes.
const theme = useThemeStore();
theme.setForcedDark(true);

onBeforeUnmount(() => {
  theme.setForcedDark(false);
  clearTimeout(sheetsTimer);
  clearTimeout(micTimer);
  clearTimeout(planTimer);
  clearTimeout(viewTimer);
});

// Scanning looks up (rather than edits) gear by bound asset, Stockwire product, or name. If a
// shared product identifier matches several pieces of gear, require an explicit crew choice.
function onScanned(value) {
  lastScan.value = value;
  const q = String(value).trim().toLowerCase();
  if (!q) {
    matchedDevice.value = null;
    matchedDevices.value = [];
    return;
  }
  // a box label's QR (issue #335) is a link to this view naming the box
  const labelled = labelDeviceId(value, jobId);
  const matches = gear.value.filter((d) => {
    if (labelled) return d.id === labelled;
    const a = d.attributes || {};
    const identifiers = [
      d.stockwire_device_id,
      a.stockwire_asset_code,
      a.stockwire_asset_tag,
      a.stockwire_asset_serial,
      a.stockwire_asset_barcode,
      a.stockwire_asset_qr_code,
      a.stockwire_asset_rfid,
      a.stockwire_asset_id, // legacy records only; new bindings use the top-level ID
      a.stockwire_product_id,
      d.stockwire_product_id,
    ];
    return identifiers.some((identifier) => String(identifier ?? '').trim().toLowerCase() === q);
  });
  const candidates =
    matches.length > 0
      ? matches
      : gear.value.filter((device) => device.name.toLowerCase().includes(q));
  matchedDevices.value = candidates;
  matchedDevice.value = candidates.length === 1 ? candidates[0] : null;
  // Keep the scan view underneath the inspector so closing it returns the crew member to scanning.
  if (matchedDevice.value) {
    openScannedDevice(matchedDevice.value);
  }
}

function selectScannedDevice(device) {
  matchedDevice.value = device;
  openScannedDevice(device);
}

function openScannedDevice(device) {
  selectedId.value = device.id;
  inspectId.value = device.id;
}

function scanCandidateDetails(device) {
  const attributes = device.attributes || {};
  return (
    [
      attributes.stockwire_asset_tag,
      attributes.stockwire_asset_serial,
      attributes.stockwire_asset_code,
      device.stockwire_product_name,
    ]
      .filter(Boolean)
      .join(' · ') || `${device.domain} · ${device.kind}`
  );
}
</script>
