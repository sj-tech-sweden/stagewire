<template>
  <q-page padding>
    <PlaceItemDialog
      v-model="placeAsk.open"
      :root="`/jobs/${jobId}`"
      :item-type="placeAsk.itemType"
      :item-name="placeAsk.itemName"
      :initial-variant="placeAsk.variant"
      :initial-list-id="placeAsk.listId"
      :lists="channelListOptions"
      :free-channels="freeChannels"
      @confirm="placeAnswered"
      @cancel="placeAnswered(null)"
    />
    <RipplePatchDialog
      v-if="placedPatch"
      v-model="placedPatchOpen"
      :root="`/jobs/${jobId}`"
      :list-id="placedPatch.list.id"
      kind="channel"
      :template="placedPatch.template"
      :rows="placedPatch.rows"
      :row-ids="placedPatch.rowIds"
      @done="graph.fetchGraph(jobId)"
    />
    <AcousticsDialog
      v-model="acousticsOpen"
      v-model:ear-cm="plotFrame.earCm.value"
      v-model:min-spl="plotFrame.minSpl.value"
      v-model:reflections="plotFrame.reflections.value"
      scope="jobs"
      :scope-id="jobId"
      :ceiling-cm="Number(plotFrame.job.value?.venue_ceiling_height_cm) || 0"
      :coverage="plotFrame.coverage.value"
      :plot-key="acousticsPlotKey"
      :surfaces="plotSurfaces"
      :modes-version="modesVersion"
      :level="plotFrame.level.value"
      :level-name="levelLabel(plotFrame.level.value)"
      @saved="plotFrame.load()"
      @select-mode="plotFrame.selectMode"
    />
    <Viewer3DDialog
      v-if="viewer3dOpen"
      v-model="viewer3dOpen"
      :title="job?.title || ''"
      :has-walls="job?.venue_has_walls !== false"
      :views="viewer3dViews"
      :save-device="saveFrom3d"
      :surfaces="plotSurfaces"
      :devices="graph.devices"
      :frame="plotFrame.frame.value"
      :device-scale="deviceScale"
      :rigging="plotRigging.overlay.value.shapes"
      :job-id="jobId"
    />
    <ReportGenerationDialog
      v-model="reportDialog"
      :job-id="jobId"
    />
    <StageboxLabelsDialog
      v-model="labelsDialog"
      :job-id="jobId"
    />
    <JobDetailsDialog
      v-model="jobDialog"
      :job-id="jobId"
      :job="job"
      @saved="reloadJob"
      @trash="trashJob"
    />
    <!-- #381: a new job from this one, or this (Stockwire, untouched) job filled from an earlier one -->
    <CopyJobDialog
      v-model="copyJobOpen"
      :source="job"
    />
    <CopyJobDialog
      v-model="fillOpen"
      :into-job="job"
      @copied="onFilled"
    />
    <!-- Asked when the linked rental job's venue is not linked to a Stagewire venue yet (#293) -->
    <StockwireVenueQuestion
      v-model="venueQuestionOpen"
      :question="venueQuestion"
      @answered="(res) => onJobChanged(res)"
    />
    <StockwireAvailabilityPanel
      v-if="stockwireStore.isEnabled"
      v-model="availabilityOpen"
      :job-id="jobId"
      :job="job"
    />
    <PolygonPointsDialog
      v-model="audiencePointsOpen"
      :title="t('stagePlot.audienceEditPoints')"
      :polygon="plotFrame.frame.value?.audience || []"
      @save="saveAudience"
    />
    <StageVenueDialog
      v-model="stageVenueOpen"
      :job-id="jobId"
      :frame="plotFrame.frame.value"
      @saved="stageVenueSaved"
      @error="(err) => $q.notify({ type: 'negative', message: errorText(err) })"
    />
    <ConflictDialog
      :conflict="graph.conflict"
      @resolve="resolveConflict"
      @discard="graph.clearConflict()"
    />

    <EcBanner
      v-if="job?.stockwire_job_id && job?.stockwire_status === 'cancelled'"
      tone="danger"
      class="q-mb-sm"
      data-testid="stockwire-cancelled"
      :text="t('stockwire.cancelled')"
    />
    <EcBanner
      v-if="canFillFromEarlier"
      class="q-mb-sm"
      data-testid="start-from-earlier"
    >
      {{ t('jobCopy.startFromEarlierHint') }}
      <template #action>
        <q-btn
          flat
          no-caps
          :label="t('jobCopy.startFromEarlier')"
          data-testid="start-from-earlier-open"
          @click="fillOpen = true"
        />
      </template>
    </EcBanner>
    <!-- data-live: the job socket's state (connecting / open / closed). "open" means the server has
         put this page in the job's room, so a test waits for it before another client writes. -->
    <JobHeader />

    <q-tabs
      :model-value="graph.mode"
      dense
      no-caps
      align="left"
      mobile-arrows
      active-color="primary"
      indicator-color="primary"
      class="q-mb-md workspace-tabs"
      data-testid="mode-toggle"
      @update:model-value="switchMode"
    >
      <q-tab
        v-for="tab in modeTabs"
        :key="tab.value"
        :name="tab.value"
        :icon="tab.icon"
        :label="tab.label"
        :data-testid="`mode-tab-${tab.value}`"
      >
        <q-badge
          v-if="tab.value === 'ready' && readiness.openCount"
          :color="readiness.blockerCount ? 'negative' : 'warning'"
          floating
          :label="readiness.openCount"
          data-testid="readiness-badge"
        />
      </q-tab>
    </q-tabs>

    <div class="row items-center q-gutter-sm q-mb-md">
      <span class="text-caption text-grey-6">{{ t('workspace.layers') }}</span>
      <q-chip
        v-for="layer in LAYERS"
        :key="layer.key"
        clickable
        dense
        :color="layers[layer.key] ? 'primary' : 'grey-7'"
        text-color="white"
        :data-testid="`layer-${layer.key}`"
        @click="layers[layer.key] = !layers[layer.key]"
      >
        {{ t(layer.label) }}
      </q-chip>
      <q-space />
      <q-chip
        v-for="phase in ['L1', 'L2', 'L3']"
        :key="phase"
        dense
        :color="LEVEL_COLOR[phases[phase].level]"
        text-color="white"
        :data-testid="`phase-${phase}`"
      >
        {{ phase }} {{ Math.round(phases[phase].watts) }} W
      </q-chip>
      <EcStatusChip
        v-if="phases.imbalanceLevel === 'warn'"
        icon="warning"
        tone="warning"
      >
        {{ t('workspace.imbalance') }} {{ graph.loads.imbalance_pct }}%
      </EcStatusChip>
    </div>

    <EcBanner
      v-if="graph.error"
      tone="danger"
      class="q-mb-md"
      data-testid="graph-error"
    >
      {{ t('workspace.loadFailed') }}: {{ graph.error }}
      <template #action>
        <q-btn
          flat
          no-caps
          :label="t('workspace.retry')"
          @click="loadWorkspace"
        />
      </template>
    </EcBanner>

    <div class="row q-col-gutter-md">
      <div
        class="col-12 col-md"
        data-testid="drop-zone"
        @dragover.prevent
        @drop.prevent="onProductDrop"
      >
        <EcEmptyState
          v-if="!graph.devices.length && !graph.loading && graph.mode === 'list'"
          icon="inventory_2"
          :text="t('workspace.empty')"
        />
        <template v-else>
          <WorkspaceCanvasMode v-if="graph.mode === 'canvas'" />
          <ChannelListEditor
            v-else-if="graph.mode === 'lists'"
            :job-id="jobId"
          />
          <DeviceEditor
            v-else-if="graph.mode === 'devices'"
            :job-id="jobId"
          />
          <LightsEditor
            v-else-if="graph.mode === 'lights'"
            :job-id="jobId"
          />
          <VideoEditor
            v-else-if="graph.mode === 'video'"
            :job-id="jobId"
          />
          <RiggingEditor
            v-else-if="graph.mode === 'power'"
            :job-id="jobId"
            @show-on-plot="showOnPlot"
          />
          <ReadinessPanel
            v-else-if="graph.mode === 'ready'"
            :job-id="jobId"
            @open="openFinding"
          />
          <WorkspaceTable
            v-else
            :job-id="jobId"
            :devices="listDevices"
            :selected-id="graph.selectedDeviceId"
            @select="select"
            @request-booking="requestBooking"
          />
        </template>

        <CableRoutingPanel
          v-if="graph.mode === 'canvas'"
          :rows="cableRows"
          :settings="plotFrame.cablePlan.value.settings"
          :cableways="plotFrame.cablePlan.value.cableways"
          :drawing="drawingWay"
          :draw-points="drawPoints"
          :reroute-key="rerouteKey"
          @toggle-hidden="toggleCableHidden"
          @reroute="startReroute"
          @reset-route="resetRoute"
          @settings="saveCableSettings"
          @draw-start="startDrawWay"
          @draw-finish="finishDrawWay"
          @draw-undo="drawPoints.pop()"
          @draw-cancel="cancelDrawWay"
          @delete-way="removeCableway"
        />

        <!-- Not on Ready for show: that tab lists the problems and links to where they are fixed. -->
        <div
          v-if="graph.mode !== 'ready'"
          class="q-mt-md"
        >
          <MultiDomainPatchDrawer
            :graph="graph"
            :update-edge="(id, changes) => graph.updateEdge(jobId, id, changes)"
            :delete-edge="(id) => graph.deleteEdge(jobId, id)"
          />
          <NetworkPatchPanel :job-id="jobId" />
        </div>
      </div>

      <!-- The inspector only takes room while something is selected, so the map and the tables
           use the full width otherwise; its close button (or Esc) hands the width back. -->
      <div
        v-if="$q.screen.gt.sm && inspectorShown"
        class="col-md-4 col-lg-3"
        data-testid="inspector-panel"
      >
        <!-- The patch drawer sits under the map (left), so a tall inspector never leaves a gap
             between them; the inspector stays in view and scrolls on its own when it is long. -->
        <q-card
          flat
          bordered
          class="inspector-sticky"
        >
          <OutletInspector
            v-if="selectedOutlet"
            :outlet="selectedOutlet"
            :groups="plotFrame.groups.value"
            :venue-id="plotFrame.job.value.venue_id"
            :job-id="jobId"
            @close="selectedOutletId = null"
            @changed="plotFrame.load()"
          />
          <DeviceInspector
            v-else
            :job-id="jobId"
            :device="graph.selectedDevice"
            :levels="inspectorLevels"
            :headroom-cm="inspectorHeadroom"
            :camera-specs="plotFrame.cameraSpecs.value"
            @request-booking="requestBooking"
            @remove="removeDevice"
            @duplicate="duplicateDevice"
            @add-from-template="addChannelsFromTemplate"
            @select="(id) => (graph.selectedDeviceId = id)"
            @convert-speaker="openSpeakerConvert"
            @close="closeInspector"
          />
        </q-card>
      </div>
    </div>

    <EcSidePanel
      v-if="$q.screen.lt.md"
      :model-value="inspectorOpen"
      side="bottom"
      size="full"
      :title="selectedOutlet ? t('workspace.venueOutlet') : t('workspace.inspector')"
      :close-label="t('workspace.closeInspector')"
      @update:model-value="(v) => !v && closeInspector()"
    >
      <OutletInspector
        v-if="selectedOutlet"
        no-head
        :outlet="selectedOutlet"
        :groups="plotFrame.groups.value"
        :venue-id="plotFrame.job.value.venue_id"
        :job-id="jobId"
        @changed="plotFrame.load()"
      />
      <DeviceInspector
        v-else
        no-head
        :job-id="jobId"
        :device="graph.selectedDevice"
        :levels="inspectorLevels"
        :headroom-cm="inspectorHeadroom"
        :camera-specs="plotFrame.cameraSpecs.value"
        @request-booking="requestBooking"
        @remove="removeDevice"
        @duplicate="duplicateDevice"
        @add-from-template="addChannelsFromTemplate"
        @select="(id) => (graph.selectedDeviceId = id)"
        @convert-speaker="openSpeakerConvert"
      />
    </EcSidePanel>

    <StockwireCatalogDrawer
      v-if="stockwireStore.isEnabled"
      v-model="catalogOpen"
      :job-id="jobId"
      :stockwire-job-id="job?.stockwire_job_id || null"
      :start-date="job?.start_date || null"
      :end-date="job?.end_date || null"
    />
    <ShareJobDialog
      v-model="shareOpen"
      :job-id="jobId"
    />
    <SpeakerConvertDialog
      v-model="convertOpen"
      :device="convertDevice"
      @convert="convertSpeaker"
    />

    <WorkspaceImportDialogs />
  </q-page>
</template>

<script setup>
import { useConfirm } from '@/composables/useConfirm';
import { apiErrorText } from '@/utils/errors';
import { usePatch } from '@/composables/usePatch';
import { formatDateTime } from '@/utils/datetime';
import { isRevisionConflict } from '@/utils/graph';
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import EcSidePanel from '@sj-tech-sweden/ui/vue/EcSidePanel.vue';
import OutletInspector from '@/components/OutletInspector.vue';
import CableRoutingPanel from '@/components/CableRoutingPanel.vue';
import { buildCableRowsFromGraph, channelEndpoint, isCableEdge } from '@/utils/graphViews';
import JobDetailsDialog from '@/components/JobDetailsDialog.vue';
import StockwireAvailabilityPanel from '@/components/StockwireAvailabilityPanel.vue';
import { useStockwireStore } from '@/stores/stockwire';
import StockwireVenueQuestion from '@/components/StockwireVenueQuestion.vue';
import StageVenueDialog from '@/components/StageVenueDialog.vue';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import ReportGenerationDialog from '@/components/ReportGenerationDialog.vue';
import StageboxLabelsDialog from '@/components/StageboxLabelsDialog.vue';
import AcousticsDialog from '@/components/AcousticsDialog.vue';
import PlaceItemDialog from '@/components/PlaceItemDialog.vue';
import RipplePatchDialog from '@/components/RipplePatchDialog.vue';
import { placedRipple } from '@/utils/ripple';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';
import { stagePlotIcon } from '@/utils/stagePlotIcons';
import {
  OUTLET_PRESET_ID,
  PRESET_CATEGORIES,
  presetColor,
  addablePresetsByCategory,
} from '@/utils/stagePlotPresets';
import { elementChannelIds, elementsFromGraph, legacyId, splitElementChanges } from '@/utils/graphViews';
import { REFRESH_EVENTS, useReadinessStore } from '@/stores/readiness';
import { useOfflineStore } from '@/stores/offline';
import { useConnectorKindsStore } from '@/stores/connectorKinds';
import { powerOverlay } from '@/utils/plotPower';
import { RIGGING_PLOT, usePlotRigging } from '@/composables/usePlotRigging';
import { shapeOf } from '@/utils/plotRigging';
import CopyJobDialog from '@/components/jobs/CopyJobDialog.vue';
import { noteJobOpened, scheduleRefresh as scheduleOfflineRefresh, warmJob } from '@/utils/offline/cache';
import ReadinessPanel from '@/components/ReadinessPanel.vue';
import { opticalViews } from '@/utils/opticalViews';
import { usePlotFrame } from '@/composables/usePlotFrame';
import { GEAR_ELEMENTS, OBJECT_TYPES, objectType } from '@/utils/plotObjects';
import { useStagePlotStore } from '@/stores/stageplot';
import {
  fitWidthZoom,
  stageCentre,
  stagePosition,
  zoomInStep,
  zoomOutStep,
} from '@/utils/plotFrame';
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, provide, ref, watch, reactive } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { notifySpecsFill } from '@/utils/stockwireSpecs';
import { api } from '@/boot/api';
import { useGraphStore } from '@/stores/graph';
import { useSelectionStore } from '@/stores/selection';
import { useConsoleFollowStore } from '@/stores/consoleFollow';
import { useLineCheckStore } from '@/stores/lineCheck';
import { elementChannelInfo } from '@/utils/channelBadge';
import { usePerformerMics } from '@/composables/usePerformerMics';
import { choirLayout } from '@/utils/choir';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useHistoryStore } from '@/stores/history';
import { useAuthStore } from '@/stores/auth';
import { useJobSocket } from '@/composables/useJobSocket';
import { useWorkspaceEvents } from '@/composables/useWorkspaceEvents';
import JobHeader from '@/components/workspace/JobHeader.vue';
import WorkspaceCanvasMode from '@/components/workspace/WorkspaceCanvasMode.vue';
import WorkspaceImportDialogs from '@/components/workspace/WorkspaceImportDialogs.vue';
import { WORKSPACE_PAGE } from '@/components/workspace/context';
import { useLiveStatus } from '@/composables/useLiveStatus';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useMixerLevelsStore } from '@/stores/mixerLevels';
import {
  PRODUCT_MIME,
  channelsOf,
  deviceFromProduct,
  convertedElementPlacement,
  duplicateDevicePayload,
  devicesShownAsElements,
  deviceHintsFor,
  plotDevicesFor,
  cableAnchorsFor,
  isPlotElement,
  isVirtual,
  linkRoleFor,
  phaseStatus,
  suggestPorts,
  visibleOnLayers,
  venueSpotOf,
} from '@/utils/workspace';
import { headroomAt, levelChoices, namedLevelsAt } from '@/utils/surfaces';
import ConflictDialog from '@/components/ConflictDialog.vue';
import DeviceInspector from '@/components/DeviceInspector.vue';
import MultiDomainPatchDrawer from '@/components/MultiDomainPatchDrawer.vue';
import NetworkPatchPanel from '@/components/NetworkPatchPanel.vue';
import StockwireCatalogDrawer from '@/components/StockwireCatalogDrawer.vue';
import SpeakerConvertDialog from '@/components/SpeakerConvertDialog.vue';
import ChannelListEditor from '@/components/ChannelListEditor.vue';
import DeviceEditor from '@/components/DeviceEditor.vue';
import LightsEditor from '@/components/LightsEditor.vue';
import VideoEditor from '@/components/VideoEditor.vue';
import RiggingEditor from '@/components/RiggingEditor.vue';
import ShareJobDialog from '@/components/ShareJobDialog.vue';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import WorkspaceTable from '@/components/WorkspaceTable.vue';
import { useGoneNotice } from '@/composables/useGoneNotice';
import { usePrompt } from '@/composables/usePrompt';

const auth = useAuthStore();
const LAYERS = [
  { key: 'audio', label: 'workspace.layerAudio' },
  { key: 'lighting', label: 'workspace.layerLighting' },
  { key: 'video', label: 'workspace.layerVideo' },
  { key: 'power', label: 'workspace.layerPower' },
];
const SIGNAL_LAYER = { audio: 'audio', dmx: 'lighting', video: 'video', power: 'power' };
const LEVEL_COLOR = { ok: 'positive', warn: 'warning', over: 'negative' };

const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const $q = useQuasar();
const confirm = useConfirm();
const prompt = usePrompt();
const graph = useGraphStore();
const selection = useSelectionStore();
const consoleFollow = useConsoleFollowStore();
const lineCheck = useLineCheckStore();
const history = useHistoryStore();
const jobId = String(route.params.jobId);
// Own the store scope now (in setup, before child components mount) so mount-time venue/job-scoped
// calls use the right prefix instead of the store's default job/null scope. load() re-asserts it.
graph.setScope('job', jobId);

const job = ref(null);
const catalogOpen = ref(false);
const availabilityOpen = ref(false);
const importing = ref(false);
// The order follows how a job is built: the plan, then each discipline (sound, lights, video,
// power and rigging), then the cross-cutting gear views.
const modeTabs = computed(() => [
  { label: t('workspace.modeCanvas'), value: 'canvas', icon: 'map' },
  { label: t('workspace.modeLists'), value: 'lists', icon: 'queue_music' },
  { label: t('workspace.modeLights'), value: 'lights', icon: 'lightbulb' },
  { label: t('workspace.modeVideo'), value: 'video', icon: 'videocam' },
  { label: t('workspace.modePower'), value: 'power', icon: 'bolt' },
  { label: t('workspace.modeDevices'), value: 'devices', icon: 'developer_board' },
  { label: t('workspace.modeList'), value: 'list', icon: 'table_rows' },
  { label: t('workspace.modeReady'), value: 'ready', icon: 'checklist' },
]);
const zoom = ref(0.3);
const deviceScale = ref(1);
// The job's roofs and floors (#269): the canvas's level picker, and the floors the selected item can
// stand on at its spot for the inspector's level picker.
const plotSurfaces = computed(() => plotFrame.job.value?.effective_surfaces || []);
// The read-only 3D view (#269, phase 4a): its own chunk, so three.js is only fetched when opened.
const Viewer3DDialog = defineAsyncComponent(() => import('@/components/Viewer3DDialog.vue'));
const viewer3dOpen = ref(false);
// Cameras and projectors for the 3D view's frustums (utils/opticalViews.js). A camera's specs come
// from the server (camera + lens + their Stockwire products), so they are loaded when the view
// opens and again when anything they are made of changes: an optics attribute, a lens or device
// link, or a co-editor's edit of the same (the graph store applies those events live).
const viewer3dViews = computed(() =>
  viewer3dOpen.value ? opticalViews(graph.devices, graph.edges, plotFrame.cameraSpecs.value) : [],
);
const OPTICS_KEYS = ['sensor_width_mm', 'focal_min_mm', 'focal_max_mm', 'max_distance_m', 'focal_mm'];
// a selected camera element needs them too, for its optics hint in the inspector
const needOptics = computed(() => {
  if (viewer3dOpen.value) return true;
  const selected = graph.devices.find((d) => d.id === graph.selectedDeviceId);
  return ['camera', 'ptz_camera'].includes(selected?.attributes?.element_type);
});
const opticsKey = computed(() =>
  needOptics.value
    ? JSON.stringify([
        graph.devices.map((d) => [d.id, d.stockwire_product_id, ...OPTICS_KEYS.map((k) => d.attributes?.[k] ?? null)]),
        // a camera's device and lens are link edges, not attributes: linking one changes its specs
        graph.edges.filter((e) => e.signal === 'link').map((e) => [e.src_device_id, e.attributes?.role, e.attributes?.legacy_target]),
      ])
    : '',
);
let opticsReload = null;
// Opening the 3D view always reloads: the specs may have been loaded long before, for the plan.
watch(viewer3dOpen, (open) => open && plotFrame.loadCameraSpecs(true));
watch([needOptics, opticsKey], ([need], [wasNeeded]) => {
  // (just opened the 3D view: the watch above has loaded already)
  if (!need || (!wasNeeded && viewer3dOpen.value)) return;
  clearTimeout(opticsReload);
  opticsReload = setTimeout(() => plotFrame.loadCameraSpecs(true), 300);
});
onBeforeUnmount(() => clearTimeout(opticsReload));
// The 3D view's aim panel saves like any placement edit: through the graph store, so it is
// versioned and published to co-editors.
async function saveFrom3d(id, changes) {
  try {
    await graph.updateDevice(jobId, id, changes);
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}
// bumped by an acoustics.ready event: the acoustics dialog loads its modes again
const modesVersion = ref(0);
const levelLabel = (id) => (id ? levelChoices(plotSurfaces.value).find((l) => l.id === id)?.name || id : '');
const inspectorLevels = computed(() => {
  const d = graph.selectedDevice;
  const f = plotFrame.frame.value;
  if (!d || d.canvas_x_cm == null || !f) return [];
  return namedLevelsAt(plotSurfaces.value, ...venueSpotOf(d, f, deviceScale.value));
});
const inspectorHeadroom = computed(() => {
  const d = graph.selectedDevice;
  const f = plotFrame.frame.value;
  if (!d || d.canvas_x_cm == null || !f) return null;
  return headroomAt(plotSurfaces.value, ...venueSpotOf(d, f, deviceScale.value), d.canvas_level);
});
// The hand tool pans a zoomed-in map by dragging; holding Space does the same until released.
const handTool = ref(false);
// phones only: shows the plot tools that are folded away to keep the plot large (see the toolbar)
const spaceHeld = ref(false);
const pan = ref({ x: 0, y: 0 });
const typing = (event) => ['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target?.tagName) || event.target?.isContentEditable;
// Fixed YYYY-MM-DD HH:mm (24h) display so the date matches what the picker edits and is not
// reformatted by the browser locale (which previously showed 12h in Swedish).
function formatEventDate(value) {
  return formatDateTime(value);
}

function onKey(event) {
  // Ctrl/Cmd+D duplicates the selected object (the browser would bookmark the page otherwise)
  if (event.type === 'keydown' && event.code === 'KeyD' && (event.ctrlKey || event.metaKey) && !typing(event)) {
    if (graph.selectedDevice) {
      event.preventDefault();
      duplicateDevice(graph.selectedDevice);
    }
    return;
  }
  if (event.code !== 'Space') return;
  // Releasing Space must always clear the hand, even if focus moved into a field or the mode
  // changed while it was held; otherwise the pan sticks on (or the next press is eaten).
  if (event.type === 'keyup') {
    // still swallow the release of a Space we claimed: on a focused button it would click it
    if (spaceHeld.value) event.preventDefault();
    spaceHeld.value = false;
    return;
  }
  if (typing(event) || graph.mode !== 'canvas') return;
  event.preventDefault();
  spaceHeld.value = true;
}
// A keyup never arrives if the window loses focus while Space is held (alt-tab, devtools).
const releaseSpace = () => {
  spaceHeld.value = false;
};
const plotFrame = usePlotFrame(jobId);
const connectMode = ref(false);
const plugins = ref([]);
const layers = reactive({ audio: true, lighting: true, video: true, power: true });

const phases = computed(() => phaseStatus(graph.loads));
const listDevices = computed(() =>
  graph.devices
    .filter((d) => !isVirtual(d) && !isPlotElement(d) && visibleOnLayers(d, layers))
    .sort((a, b) => (a.domain === b.domain ? a.position - b.position : a.domain.localeCompare(b.domain))),
);
const shownAsElements = computed(() => devicesShownAsElements(graph.edges));
// Icon hints for legacy items and cable-end anchors for devices drawn through their element; both
// are shared with the crew view (utils/workspace.js) so the two maps cannot drift apart.
const deviceHints = computed(() => deviceHintsFor(graph.devices, graph.edges));
const canvasDevices = computed(() =>
  plotDevicesFor(graph.devices, graph.edges).filter((d) => visibleOnLayers(d, layers)),
);
const cableAnchors = computed(() => cableAnchorsFor(graph.devices, graph.edges));
// Gear is on the stage plot once it has a position. Anything else is offered as a chip to place,
// so the canvas never shows gear that is not part of the plot.
const unplacedGear = computed(() =>
  graph.devices.filter(
    (d) =>
      visibleOnLayers(d, layers) &&
      !isVirtual(d) &&
      !isPlotElement(d) &&
      !shownAsElements.value.has(d.id) &&
      (d.canvas_x_cm == null || d.canvas_y_cm == null),
  ),
);
// Camera and projector views of the placed plot elements (see utils/plotViews.js).
const viewShapes = computed(() => {
  const elements = elementsFromGraph(graph.devices, graph.edges);
  const byLegacy = new Map(graph.devices.map((d) => [legacyId(d), d]));
  return plotFrame.viewShapes(elements, (el) => byLegacy.get(el.linked_device_id)?.attributes || null);
});
// Channels are virtual nodes (no stage position) and are the true endpoint of a source signal, but
// on the stage plot the physical connection lands on the mixer. So any edge that terminates on a
// channel is drawn to the channel's parent mixer instead — a mic into channel 3 reads as mic -> mixer.
const channelToMixer = computed(() => {
  const listToMixer = new Map();
  for (const d of graph.devices) {
    if ((d.kind === 'mixer' || d.device_type === 'mixer') && d.sound_list_id) {
      listToMixer.set(d.sound_list_id, d.id);
    }
  }
  const map = new Map();
  for (const d of graph.devices) {
    if (d.kind !== 'channel') continue;
    const listId = d.attributes?.list_id;
    const mixerId = listId && listToMixer.get(listId);
    if (mixerId) map.set(d.id, mixerId);
  }
  return map;
});
const canvasEdges = computed(() => {
  // Edges a routed cable stands for (chain hops, sources, every device-to-device run) are never
  // drawn as straight lines: they show as cables under Show cables, and with it off nothing is
  // drawn for them. What is left are edges to a virtual node (a channel, a universe), which keep
  // their line and layer toggle.
  const map = channelToMixer.value;
  const nodesById = new Map(graph.devices.map((d) => [d.id, d]));
  const out = [];
  for (const e of graph.edges) {
    if (e.signal === 'link') continue;
    if (isCableEdge(e, nodesById)) continue;
    if (layers[SIGNAL_LAYER[e.signal]] === false) continue;
    const src = map.get(e.src_device_id) ?? e.src_device_id;
    // a source feeding a soft-patched strip is drawn to the stagebox it is patched to, not the mixer
    const dstChannel = nodesById.get(e.dst_device_id);
    const dst = map.has(e.dst_device_id)
      ? channelEndpoint(dstChannel, e.src_device_id, map.get(e.dst_device_id), nodesById)
      : e.dst_device_id;
    if (src === dst) continue; // a resolved self-loop (channel->channel of one mixer) is not drawn
    out.push({ ...e, src_device_id: src, dst_device_id: dst });
  }
  return out;
});
const riggingSummary = ref(null);
// Rigging on the plot (#383): trusses and hang points, drawn with the same clicks as a cableway
// (the canvas's drawing mode; the page routes the clicks here while a rigging draw is on).
const plotRigging = usePlotRigging({
  jobId,
  graph,
  auth,
  show: plotFrame.show,
  summary: computed(() => riggingSummary.value),
  beforeDraw: () => {
    cancelDrawWay();
    cancelAudience();
    rerouteKey.value = null;
  },
  openPlot: () => switchMode('canvas'),
  notifyError: (err) => $q.notify({ type: 'negative', message: apiErrorText(err) }),
  defaultName: (kind, n) => `${t(kind === 'line' ? 'rigging.trussDefault' : 'rigging.pointDefault')} ${n}`,
});
provide(RIGGING_PLOT, plotRigging);
// a truss half drawn is dropped when the plot is left
watch(
  () => graph.mode,
  (mode) => mode !== 'canvas' && plotRigging.cancel(),
);
// The power layer (#382) and the rigging layer (#383): each power node's status and each rigging
// point's load come from the rigging evaluation on the server (the same as the Rigging & power
// tab, keyed by graph node id), read while a layer needs it and again, debounced, after any change
// to the graph (a move, a plug, a rating, a hung fixture: the store follows every graph event live).
const connectorKinds = useConnectorKindsStore();
let summaryTimer = null;
let summarySeq = 0;
const selectedRiggingPoint = computed(() => graph.selectedDevice?.kind === 'rigging_point');
// the 3D view colours its trusses by load whether the plot layer is on or not
const summaryNeeded = () =>
  plotFrame.show.power.value ||
  (plotRigging.hasShapes.value && (plotFrame.show.rigging.value || viewer3dOpen.value)) ||
  selectedRiggingPoint.value;
function loadRiggingSummary() {
  clearTimeout(summaryTimer);
  if (!summaryNeeded()) return;
  summaryTimer = setTimeout(async () => {
    // only the newest answer counts: an older, slower one must not put back old statuses
    const seq = ++summarySeq;
    try {
      const { data } = await api.get(`/jobs/${jobId}/graph/rigging/summary`);
      if (seq === summarySeq) riggingSummary.value = data;
    } catch {
      /* the layers keep the last statuses they had */
    }
  }, 300);
}
watch(
  () => plotFrame.show.power.value,
  (on) => {
    if (on && !connectorKinds.power.length) connectorKinds.fetchPower().catch(() => {});
  },
  { immediate: true },
);
watch(summaryNeeded, (on) => on && loadRiggingSummary(), { immediate: true });
watch(
  () =>
    `${graph.devices.map((d) => `${d.id}:${d.revision}`).join()}|${graph.edges.map((e) => `${e.id}:${e.revision}`).join()}`,
  loadRiggingSummary,
);
const powerLayer = computed(() => {
  if (!plotFrame.show.power.value) return null;
  const overlay = powerOverlay({
    devices: graph.devices,
    edges: graph.edges,
    summary: riggingSummary.value,
    connectors: connectorKinds.power,
  });
  return plotFrame.show.powerLoads.value ? overlay : { ...overlay, loads: [] };
});
// "Show on plot" on the Rigging & power tab: a power node is placed if it is not on the plot yet (an
// edit, so editors only), then the plot opens with it selected.
async function showOnPlot(deviceId) {
  const device = graph.devices.find((d) => d.id === deviceId);
  if (!device) return;
  if (device.kind === 'rigging_point') {
    // a truss is drawn rather than placed: one with no shape yet starts the truss tool for it
    // (editors; a viewer just sees the plot with it selected)
    if (!shapeOf(device) && auth.canEdit) {
      plotRigging.start(deviceId, 'line');
    } else {
      plotFrame.show.rigging.value = true;
      switchMode('canvas');
    }
    graph.selectedDeviceId = deviceId;
    return;
  }
  if ((device.canvas_x_cm == null || device.canvas_y_cm == null) && auth.canEdit) await placeGear(device);
  plotFrame.show.power.value = true;
  layers.power = true; // the power gear itself, which the Power layer filter can hide
  switchMode('canvas');
  graph.selectedDeviceId = deviceId;
}

const inspectorOpen = computed(() => Boolean(graph.selectedDevice) || Boolean(selectedOutlet.value));

// Closing the inspector deselects what it shows; the column then disappears and the map / tables
// take the full width again. Esc does the same unless the user is typing or a dialog is open.
function closeInspector() {
  graph.selectedDeviceId = null;
  selectedOutletId.value = null;
}
function onEscape(event) {
  if (event.key !== 'Escape' || !inspectorOpen.value || event.defaultPrevented) return;
  const el = event.target;
  const typing = el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);
  if (typing || document.querySelector('.q-dialog, .q-menu')) return;
  closeInspector();
}
onMounted(() => window.addEventListener('keydown', onEscape));
onBeforeUnmount(() => window.removeEventListener('keydown', onEscape));

const modeKey = `sw_ws_mode_${jobId}`;
const errorText = (err) => apiErrorText(err);
// the one patch dialog (#263): a connection drawn onto a taken socket asks to move it
const patcher = usePatch();

let checkTimer = null;
function scheduleChecks() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(() => graph.refreshChecks(jobId).catch(() => {}), 400);
}

// After an undo / redo / restore (this tab's own, or another tab's announced over the socket) a lot
// of rows can have changed at once: reload the graph, the stage frame and the job instead of
// patching. The channel lists and the console panel read the graph store, so they follow.
let restoreTimer = null;
function onHistoryRestore() {
  clearTimeout(restoreTimer);
  restoreTimer = setTimeout(async () => {
    await Promise.all([loadWorkspace(), reloadJob()]);
    scheduleChecks();
  }, 150);
}

// Changes other people make arrive here. The graph events keep the store (and so the channel lists,
// the console panel and the canvas) current; `job.update` changes the job itself (title, dates,
// venue, notes), which lives outside the graph, so the header and plot frame are reloaded; and every
// data event refreshes the undo / redo state, which is also affected by other people's writes.
// Fields of the job that change what the stage plot draws. Only a change in one of these (and not
// the echo of this browser's own write, which changes nothing) reloads the plot frame; reloading it
// on every `job.update` would redraw the canvas under the user's mouse.
const PLOT_JOB_KEYS = [
  'venue_id',
  'stage_width_cm',
  'stage_height_cm',
  'stage_x_cm',
  'stage_y_cm',
  'venue_width_cm',
  'venue_height_cm',
  'venue_footprint_shape',
  'venue_stage_shape',
  'cable_plan',
  'audience_polygon',
  'venue_footprint_polygon',
  'venue_stage_polygon',
  'venue_stage_deck_height_cm',
  'venue_stage_stairs',
  'venue_ceiling_height_cm',
  'venue_surfaces',
  // the walls reflect in the level map, so a change to them redraws it too
  'venue_has_walls',
  'venue_wall_sides',
  'target_spl_db',
  'listening_height_cm',
];
let plotTimer = null;
// "Refresh when the job opens" (#293): stockwire-rental has no webhook, so a linked job copies the
// fields rental owns (dates, customer, location, status, venue) each time it is opened. Changes
// come back through the socket as stockwire.job.upsert (and are applied here too, for the case the
// socket is not open yet). Runs in the background; an unreachable Stockwire only logs.
const venueQuestion = ref(null);
const venueQuestionOpen = ref(false);
async function refreshFromStockwire() {
  if (!job.value?.stockwire_job_id) return;
  try {
    const result = await stockwireStore.refreshJob(jobId);
    if (result.changed) {
      const { data } = await api.get(`/jobs/${jobId}`);
      onJobChanged(data);
    }
    if (result.venue_question) {
      venueQuestion.value = {
        direction: 'fromStockwire',
        jobId,
        name: result.venue_question.name,
        options: result.venue_question.candidates || [],
      };
      venueQuestionOpen.value = true;
    }
  } catch (err) {
    console.warn('Could not refresh the job from Stockwire', err);
  }
}
function onJobChanged(payload) {
  if (!payload || !job.value) return;
  const before = job.value;
  const plotChanged = PLOT_JOB_KEYS.some(
    (k) => k in payload && JSON.stringify(payload[k]) !== JSON.stringify(before[k]),
  );
  job.value = { ...before, ...payload };
  if (plotChanged) {
    clearTimeout(plotTimer);
    plotTimer = setTimeout(() => plotFrame.load(), 300);
  }
}
// "Send to utility" is manual, so tell people when a change (theirs or a co-editor's) means a
// linked Link/Mixing Station is out of date. The server decides what counts: only the scopes that
// utility writes (names and colours always; 48V, patch, DCA, sends, stereo only when switched on).
// Debounced so a burst of edits is one check, and toasted once per newly unsent kind of change.
const syncStore = useSyncUtilitiesStore();
let unsentTimer = null;
function scheduleUnsentCheck(delay = 1500) {
  clearTimeout(unsentTimer);
  unsentTimer = setTimeout(async () => {
    try {
      if (!syncStore.utilities.length) await syncStore.load();
      for (const item of await syncStore.refreshUnsent(jobId)) {
        const utility = syncStore.utilities.find((u) => u.id === item.utilityId);
        $q.notify({
          type: 'warning',
          icon: 'cloud_sync',
          timeout: 8000,
          message: t('console.syncUnsent', {
            utility: utility?.name || '',
            scopes: item.scopes.map((scope) => t(`console.syncScope.${scope}`)).join(', '),
          }),
        });
      }
    } catch {
      /* a failed check only means no hint this time */
    }
  }, delay);
}
onMounted(() => scheduleUnsentCheck(500));
onBeforeUnmount(() => clearTimeout(unsentTimer));

// Live-sync status: a badge while the socket is down, and a full reload when it comes back, since
// what others changed in the meantime was never delivered (useLiveStatus).
const live = useLiveStatus(onHistoryRestore);
const goneNotice = useGoneNotice();
// Set while this tab moves its own job to the trash: the socket's job.delete for it must not pop the
// "deleted elsewhere" notice over the way back to the job list.
let trashingSelf = false;
const notifyGone = (...args) => {
  if (!trashingSelf) goneNotice(...args);
};
const mixerLevels = useMixerLevelsStore();
const lightingNetwork = useLightingNetworkStore();
const onEvent = useWorkspaceEvents({
  jobId,
  graph,
  history,
  lineCheck,
  syncStore,
  consoleFollow,
  mixerLevels,
  plotFrame,
  modesVersion,
  notifyGone,
  scheduleChecks,
  scheduleUnsentCheck,
  onHistoryRestore,
  onJobChanged,
});
// The "Ready for show" tab (issue #379) reads again, debounced, after the job's data changed, so its
// badge and list follow every co-editor's edit (AGENTS.md section 11).
const readiness = useReadinessStore();
const offline = useOfflineStore();
readiness.load(jobId);
onBeforeUnmount(() => readiness.clear());
// Live status that is not part of the job's data (meters, selection, receiver status, Link and
// screen presence): it never changes the offline copy.
const NOT_JOB_DATA = /^(mixer\.|shure\.status|line_check\.|sync\.|display\.|lighting\.link\.|lighting\.console\.)/;
function onJobEvent(event) {
  onEvent(event);
  if (REFRESH_EVENTS.test(event?.type || '')) readiness.scheduleRefresh();
  // the offline copy (issue #380) follows co-editors' changes too, debounced
  if (event?.type && !NOT_JOB_DATA.test(event.type)) scheduleOfflineRefresh(api, jobId);
}
const socket = useJobSocket(jobId, onJobEvent, null, (status) => {
  live.onStatus(status);
  if (status === 'open') {
    mixerLevels.opened();
    lightingNetwork.monitorOpened();
    // ticks sent while the socket was down were missed: read the checks shown again (issue #344)
    lineCheck.reload(jobId);
    // events sent while the socket was down were missed
    readiness.scheduleRefresh(0);
  }
});
mixerLevels.setSender(socket.send);
lightingNetwork.setMonitorSender(socket.send);

// The user's own changes after a conflict are sent again; if that fails they are told why (the
// dialog has already closed, so the draft is part of the message).
async function resolveConflict(resolution) {
  try {
    await graph.resolveConflict(resolution);
  } catch (err) {
    if (!isRevisionConflict(err)) {
      $q.notify({ type: 'negative', message: `${t('workspace.conflictFailed')}: ${errorText(err)}` });
    }
  }
}

function select(id) {
  selectedOutletId.value = null;
  // a pick by hand on the plot ends following the console's PAFL (issue #339)
  consoleFollow.stop();
  graph.selectedDeviceId = id;
  // also when the id is unchanged (a tap on empty plot clears a selection carried over from the
  // list, which never set selectedDeviceId; see the watchers below)
  selection.selectElement(id);
}

// --- Selection shared with the channel list (issue #324) -------------------------------------------
// The plot and the list are separate modes (on every screen size), so "shared" means the pick
// carries over when switching. stores/selection.js holds it; this page keeps it in step with
// graph.selectedDeviceId (the canvas outline and the inspector):
// - on the plot, whatever selects a device (a tap, a new or duplicated item, the inspector's own
//   links) is mirrored into the shared selection, which lights the item's rows in the list;
// - a row picked in the list names the item; it becomes the plot's selection when the plot is shown
//   again and is scrolled into view. With the side inspector (gt.sm) it opens the inspector, as a
//   tap on the plot would. Below that (phones, tablets) the inspector is a bottom sheet that would
//   cover the item just brought into view, so there the item only gets the canvas's hint outline
//   (`hint-id`, not a selection: delete, duplicate and nudge still act on selectedDeviceId only) and a
//   tap selects it and opens it.
// - while the list is shown with an item's inspector open, picking another row switches
//   the inspector to that row's item (closes it below gt.sm), so it never shows an item the list no
//   longer has selected.
const workspaceCanvas = ref(null);
// each plot item's channel badge and list (issue #325), from the live graph
// A performer tied to a mic plan person shows the mic they hold in the running song as its badge
// while the show runs ("Anna · Mic 3"); its channel list under it stays as it is.
const performerMics = usePerformerMics(jobId, computed(() => graph.devices));
const channelInfo = computed(() => {
  const info = elementChannelInfo(graph.devices, graph.edges);
  for (const [id, text] of performerMics.value) info.set(id, { ...(info.get(id) || { channels: [], lines: [] }), badge: text });
  return info;
});
// The selection belongs to one job: cleared now, in setup, so nothing mounted while the job loads
// (the list, when Sound is the saved mode) sees the previous job's pick, and again on leaving.
selection.clear();
consoleFollow.stop();
lineCheck.clear();
onBeforeUnmount(() => {
  selection.clear();
  consoleFollow.stop();
  lineCheck.clear();
});
// Off the plot (the list with the inspector beside it), following one of the inspector's links to
// another item moves the shared selection too, so the lit rows always match the inspector's item.
watch(
  () => graph.selectedDeviceId,
  (id) => {
    if (graph.mode === 'canvas') selection.selectElement(id);
    else if (id && id !== selection.elementId && graph.selectedDevice?.kind === 'plot_element') selection.selectElement(id);
  },
);
watch(
  () => selection.seq,
  () => {
    // a channel in PAFL on the console (issue #339) acts like a row picked in the list
    if (!['list', 'console'].includes(selection.origin) || graph.selectedDevice?.kind !== 'plot_element') return;
    graph.selectedDeviceId = $q.screen.gt.sm ? selection.elementId : null;
  },
);
watch(
  () => graph.mode,
  async (mode) => {
    if (mode !== 'canvas' || !['list', 'console'].includes(selection.origin)) return;
    const id = selection.elementId;
    // gear opened from a chain in the list (not a plot item) keeps its inspector when the row picked
    // has no item
    const showsItem = graph.selectedDevice?.kind === 'plot_element';
    if ($q.screen.gt.sm && (id || showsItem)) graph.selectedDeviceId = id;
    else if (!$q.screen.gt.sm && showsItem) graph.selectedDeviceId = null;
    if (!id) return;
    // the canvas mounts with the mode (v-if), and measures its host width on mount
    await nextTick();
    requestAnimationFrame(() => workspaceCanvas.value?.bringIntoView(id));
  },
);

// A "Ready for show" finding opened (issue #379): the mode where it is fixed, and its item selected
// there. The target id is whatever id its area uses (a node id, a channel's public id, a power
// node's power_id), so it is matched against each. A channel row lights up and scrolls into view
// like a pick made on the plot; anything else opens in the inspector. Nothing is changed.
function openFinding(finding) {
  const id = finding.target?.id;
  const node = id
    ? graph.devices.find((d) => d.id === id || legacyId(d) === id || d.attributes?.power_id === id)
    : null;
  switchMode(finding.target?.mode || 'canvas');
  if (!node) return;
  if (node.kind === 'channel') selection.selectChannel(node.id, 'readiness');
  else if (node.kind !== 'output') graph.selectedDeviceId = node.id;
}

async function switchMode(mode) {
  graph.setMode(mode);
  try {
    localStorage.setItem(modeKey, graph.mode);
  } catch {
    /* storage unavailable */
  }
}

// `level` comes only when the drop took the item off its floor (WorkspaceCanvas.onDrop)
async function move({ id, x, y, level }) {
  try {
    await graph.updateDevice(jobId, id, {
      canvas_x_cm: x,
      canvas_y_cm: y,
      ...(level === undefined ? {} : { canvas_level: level }),
    });
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Dropping a connection on a venue outlet marker plugs the gear into that outlet: the outlet's
// power group (or the outlet alone) becomes a source in the power tree and the gear is plugged
// into it. A speaker or screen element needs a device to take power; the server says if not.
async function plugIntoOutlet(srcId, outletId) {
  const gear = graph.devices.find((d) => d.id === srcId);
  try {
    const { node, connector } = await graph.outletSource(jobId, outletId);
    await graph.assignLoad(jobId, srcId, { power_node_id: node.id, power_connector: connector });
    $q.notify({ type: 'positive', message: t('workspace.pluggedInto', { name: gear?.name || '', outlet: node.name }) });
    plotFrame.load();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Outlets belong to the venue; moving one on the map saves its place for every job in that venue.
async function moveOutlet({ id, x, y }) {
  const venueId = plotFrame.job.value?.venue_id;
  if (!venueId) return;
  try {
    await api.patch(`/venues/${venueId}/power-outlets/${id}`, { x_cm: x, y_cm: y });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
  await plotFrame.load();
}

async function connectDevices({ srcId, dstId }) {
  if (String(dstId).startsWith('outlet:')) {
    await plugIntoOutlet(srcId, dstId.slice('outlet:'.length));
    return;
  }
  const src = graph.devices.find((d) => d.id === srcId);
  const dst = graph.devices.find((d) => d.id === dstId);
  if (isPlotElement(src)) {
    try {
      await graph.createEdge(jobId, {
        signal: 'link',
        src_device_id: srcId,
        src_port: 'link',
        dst_device_id: dstId,
        dst_port: linkRoleFor(dst),
      });
    } catch (err) {
      $q.notify({ type: 'negative', message: errorText(err) });
    }
    return;
  }
  const fit = suggestPorts(src, dst);
  if (!fit) {
    $q.notify({ type: 'negative', message: t('workspace.noFreePorts', { from: src.name, to: dst.name }) });
    return;
  }
  // When the destination is a mixer, terminate the edge on its first channel rather than the
  // mixer's physical jack — the channel is the true end of the signal chain (a mic or a digital
  // stagebox lands on the channel). Downstream the channel feeds the bus/PA as before.
  let dstDeviceId = dstId;
  let dstPortId = fit.dstPort;
  if (fit.signal === 'audio' && dst && (dst.kind === 'mixer' || dst.device_type === 'mixer')) {
    const chs = channelsOf(graph.devices, dst.sound_list_id);
    if (chs.length) {
      dstDeviceId = chs[0].id;
      dstPortId = 'in';
    }
  }
  const payload = {
    signal: fit.signal,
    src_device_id: srcId,
    src_port: fit.srcPort,
    dst_device_id: dstDeviceId,
    dst_port: dstPortId,
    channels: 1,
  };
  // A socket another chain or cable holds answers a structured 409 (socket_in_use, #263): the
  // same "Move it here?" question as every other patch surface, then a retry with move.
  const create = (force) => patcher.withMove((move) => graph.createEdge(jobId, payload, { force, move }));
  try {
    await create(false);
  } catch (err) {
    const detail = err.response?.data?.detail;
    if (detail?.code === 'invalid_connection') {
      $q.notify({
        type: 'negative',
        message: `${t('workspace.connectFailed')}: ${detail.issues.map((i) => i.message).join('; ')}`,
        actions: [
          {
            label: t('workspace.connectForce'),
            color: 'white',
            handler: () => create(true).catch((e) => $q.notify({ type: 'negative', message: errorText(e) })),
          },
        ],
      });
    } else {
      $q.notify({ type: 'negative', message: errorText(err) });
    }
  }
}

const specsBusy = ref(false);

// Fill empty size / weight / power on this job's Stockwire gear from the catalog, then say how
// many devices changed. Realtime events update the canvas; nothing is overwritten server-side.
async function updateFromStockwire() {
  specsBusy.value = true;
  try {
    notifySpecsFill($q, t, await graph.fillStockwireSpecs(jobId));
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  } finally {
    specsBusy.value = false;
  }
}

async function onProductDrop(event) {
  const raw = event.dataTransfer?.getData(PRODUCT_MIME);
  if (!raw) return;
  const products = JSON.parse(raw);
  const canvas = event.target.closest?.('[data-testid="workspace-canvas"]');
  const rect = canvas?.getBoundingClientRect();
  try {
    const payloads = products.map((product, index) => {
      const device = deviceFromProduct(product);
      if (rect && graph.mode === 'canvas') {
        const at = stagePosition(
          event.clientX + index * 20 - rect.left,
          event.clientY + index * 20 - rect.top,
          zoom.value,
          plotFrame.frame.value,
          pan.value,
        );
        device.canvas_x_cm = at.x;
        device.canvas_y_cm = at.y;
      }
      return device;
    });
    const created = await graph.createDevices(jobId, payloads);
    $q.notify({ type: 'positive', message: t('workspace.added', { n: created.length }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// The map's column changes width when the inspector opens or closes (and on a window resize). A
// map that was showing the whole venue at the fitted zoom would otherwise end up wider than its
// column, so the canvas switches to a panned viewport pinned to the top-left corner and shows only
// the stage. So while the zoom is still the one fitCanvas chose, a new width refits it; a zoom the
// user chose themselves is left alone.
let fittedZoom = null;
function fitCanvas() {
  const width = document.querySelector('[data-testid="workspace-canvas"]')?.clientWidth || 800;
  zoom.value = fitWidthZoom(plotFrame.frame.value, width);
  fittedZoom = zoom.value;
}
watch(zoom, (value) => {
  if (value !== fittedZoom) fittedZoom = null;
});
function onCanvasResize() {
  if (fittedZoom !== null && plotFrame.frame.value) fitCanvas();
}

async function placeGear(device) {
  const centre = stageCentre(plotFrame.frame.value);
  const offset = (graph.devices.filter((d) => d.canvas_x_cm != null).length % 5) * 20;
  try {
    await graph.updateDevice(jobId, device.id, {
      canvas_x_cm: centre.x + offset,
      canvas_y_cm: centre.y + offset,
    });
  } catch (err) {
    if (!isRevisionConflict(err)) $q.notify({ type: 'negative', message: errorText(err) });
  }
}

async function loadPlugins() {
  if (plugins.value.length) return;
  plugins.value = await graph.exportPlugins(jobId).catch(() => []);
}

async function exportList(list, plugin) {
  try {
    const { blob, filename } = await graph.exportList(jobId, list.id, plugin.key);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    $q.notify({ type: 'negative', message: t('workspace.exportFailed') });
  }
}

const importInput = ref(null);
// Import dropdown: per-channel-list base scenes and Wireless Workbench.
const baseFileInput = ref(null);
const baseImportOpen = ref(false);
const baseImportKind = ref('qu');
const baseImportListId = ref(null);
const baseImportFile = ref(null);
const baseUploading = ref(false);
const existingBaseFiles = ref([]);
const baseFileAccept = computed(() =>
  baseImportKind.value === 'qu' ? '.dat' : '.msz,application/zip'
);
// channels in the job's lists that no plot item has yet: the add dialog offers them to the new item
const freeChannels = computed(() => {
  const taken = new Set(stagePlot.elements.flatMap((e) => (e.linked_channel_ids || []).map(String)));
  // a channel's list_id may be the list's legacy id; the dialog's lists use node ids
  const listNode = new Map(graph.channelLists.flatMap((l) => [[String(l.id), l.id], [String(legacyId(l)), l.id]]));
  return graph.devices
    // a row nobody named ("", "Ch 4", "Input 3 L" from a mixer import) is not offered: the dialog
    // already fills those first (IMPORT_LABEL in api/app/domains/audio/place_service.py)
    .filter((d) => d.kind === 'channel' && !taken.has(String(legacyId(d))))
    .filter((d) => {
      const label = String(d.attributes?.source_label ?? d.name ?? '').trim();
      return label && !/^(?:ch|in|input|st)\s*\d+(?:\s*[lr])?$/i.test(label);
    })
    .sort((a, b) => (a.attributes?.channel_number || 0) - (b.attributes?.channel_number || 0))
    .map((d) => ({
      value: String(legacyId(d)),
      label: `${d.attributes?.channel_number ?? ''} ${d.name}`.trim(),
      listId: listNode.get(String(d.attributes?.list_id)) || null,
    }));
});
const channelListOptions = computed(() =>
  graph.channelLists.map((list) => ({ label: list.name, value: list.id }))
);
const wwbFileInput = ref(null);
const wwbPickOpen = ref(false);
const wwbImporting = ref(false);
const wwbParseOpen = ref(false);
const wwbParseRows = ref([]);
const wwbParseChannels = ref([]);
const wwbListId = ref(null);
const wwbParseFile = ref(null);
const wwbMapping = ref([]);
const reportDialog = ref(false);
const labelsDialog = ref(false);
const shareOpen = ref(false);
const stageVenueOpen = ref(false);

// Outlets belong to the venue. A job without a venue gets one (after a confirmation) made from its
// current stage and venue sizes, so adding an outlet here needs no detour through the venues.
async function ensureVenue() {
  // Tapped before the plot frame has loaded the job, `job` is still null and the job would look
  // venue-less: the user was asked to create a new venue for a job that already has one.
  if (!plotFrame.job.value) await plotFrame.load();
  const current = plotFrame.job.value;
  if (current?.venue_id) return current.venue_id;
  const name = current?.venue_name || current?.title || t('workspace.newVenue');
  const confirmed = await new Promise((resolve) => {
    confirm({
      title: t('workspace.addOutletOnMap'),
      message: t('workspace.createVenueConfirm', { name }),
      okLabel: t('workspace.addOutletOnMap'),
    })
      .onOk(() => resolve(true))
      .onCancel(() => resolve(false))
      .onDismiss(() => resolve(false));
  });
  if (!confirmed) return null;
  const frame = plotFrame.frame.value;
  const { data: venue } = await api.post('/venues', {
    name,
    venue_width_cm: frame.venueW,
    venue_height_cm: frame.venueH,
    stage_x_cm: frame.stageX,
    stage_y_cm: frame.stageY,
    stage_width_cm: frame.stageW,
    stage_height_cm: frame.stageH,
    audience_polygon: frame.audience,
  });
  await api.put(`/jobs/${jobId}/venue`, { venue_id: venue.id });
  await reloadJob();
  return venue.id;
}

async function addOutletOnMap() {
  try {
    const venueId = await ensureVenue();
    if (!venueId) return;
    const centre = stageCentre(plotFrame.frame.value, 20);
    const { data: outlet } = await api.post(`/venues/${venueId}/power-outlets`, {
      name: `${t('workspace.venueOutlet')} ${plotFrame.outlets.value.length + 1}`,
      connector: 'schuko',
      x_cm: centre.x,
      y_cm: centre.y,
    });
    await plotFrame.load();
    plotFrame.show.outlets.value = true;
    selectOutlet(outlet.id);
    $q.notify({ type: 'positive', message: t('workspace.outletAdded', { name: outlet.name }) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A venue outlet picked on the map is shown in the inspector in place of a device.
const selectedOutletId = ref(null);
const selectedOutlet = computed(
  () => plotFrame.outlets.value.find((o) => o.id === selectedOutletId.value) || null,
);
function selectOutlet(id) {
  selectedOutletId.value = id;
  graph.selectedDeviceId = null;
}

// The column opens only once the pointer is released. Pressing on a device selects it at once, and
// opening the column then would resize the map under the pointer in the middle of the drag; closing
// is immediate. (Keyboard and programmatic selections have no pointer down, so they open at once.)
const pointerDown = ref(false);
const inspectorShown = ref(false);
watch([inspectorOpen, pointerDown], ([open, down]) => {
  if (!open) inspectorShown.value = false;
  else if (!down) inspectorShown.value = true;
});
function onPointerDown() {
  pointerDown.value = true;
}
function onPointerUp() {
  // after the click that ends the gesture has been handled
  setTimeout(() => {
    pointerDown.value = false;
  }, 0);
}
onMounted(() => {
  window.addEventListener('pointerdown', onPointerDown, true);
  window.addEventListener('pointerup', onPointerUp, true);
  window.addEventListener('pointercancel', onPointerUp, true);
});
onBeforeUnmount(() => {
  window.removeEventListener('pointerdown', onPointerDown, true);
  window.removeEventListener('pointerup', onPointerUp, true);
  window.removeEventListener('pointercancel', onPointerUp, true);
});

// Cables are derived from the chains and routed along the cableways (utils/cables.js); only the
// settings and the cableways are stored, on the job. Drawing a cableway adds points with a click
// on the map and saves the way when finished.
const drawingWay = ref(false);

// The audience area (venue cm) is outlined with clicks on the map and saved on the job; cables
// avoid it. "Save as the venue's area" keeps it for the next job in that venue.
const drawingAudience = ref(false);
const audiencePoints = ref([]);
const startAudience = () => {
  cancelDrawWay();
  plotRigging.cancel();
  rerouteKey.value = null;
  audiencePoints.value = [];
  drawingAudience.value = true;
};
const cancelAudience = () => {
  drawingAudience.value = false;
  audiencePoints.value = [];
};
// typed-in corner coordinates for the audience area (see PolygonPointsDialog)
const audiencePointsOpen = ref(false);

async function saveAudience(polygon) {
  try {
    await api.patch(`/jobs/${jobId}`, { audience_polygon: polygon });
    await plotFrame.load();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
async function finishAudience() {
  if (audiencePoints.value.length < 3) return;
  const polygon = audiencePoints.value;
  cancelAudience();
  await saveAudience(polygon);
}
async function saveAudienceToVenue() {
  try {
    await api.patch(`/venues/${plotFrame.job.value.venue_id}`, {
      audience_polygon: plotFrame.frame.value.audience,
    });
    $q.notify({ type: 'positive', message: t('workspace.audienceSavedToVenue') });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
const drawPoints = ref([]);
const cableRows = computed(() => {
  if (!graph.devices.length) return [];
  const frame = plotFrame.frame.value;
  return buildCableRowsFromGraph({
    devices: graph.devices,
    edges: graph.edges,
    plan: plotFrame.job.value?.cable_plan,
    audience: frame.audience,
    stageOffset: [frame.stageX, frame.stageY],
  });
});
// Device-to-device runs follow the layer toggles of the signal they carry (hide Power and the power
// cables go); patch cables have no signal of their own and stay.
const visibleCableRows = computed(() =>
  cableRows.value.filter((row) => !row.signal || layers[SIGNAL_LAYER[row.signal]] !== false),
);
const startDrawWay = () => {
  cancelAudience();
  plotRigging.cancel();
  rerouteKey.value = null;
  drawPoints.value = [];
  drawingWay.value = true;
};
const cancelDrawWay = () => {
  drawingWay.value = false;
  drawPoints.value = [];
};
function finishDrawWay() {
  if (drawPoints.value.length < 2) return;
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({
    ...plan,
    cableways: [...plan.cableways, { id: crypto.randomUUID(), points: drawPoints.value }],
  });
  cancelDrawWay();
}
const removeCableway = (id) => {
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({ ...plan, cableways: plan.cableways.filter((w) => w.id !== id) });
};
// A cable's route is stored per cable key in cable_plan.routes: { mode: 'auto'|'manual', waypoints,
// hidden }. The key is derived from the chain (utils/cables.js), so it survives a reload. Starting
// a reroute keeps the existing waypoints of a manual route; hiding is independent of the mode.
const rerouteKey = ref(null);
const rerouteRow = computed(() => cableRows.value.find((r) => r.key === rerouteKey.value) || null);
const rerouteWaypoints = computed(() => plotFrame.cablePlan.value.routes[rerouteKey.value]?.waypoints || []);
function updateRoute(key, patch) {
  const plan = plotFrame.cablePlan.value;
  const current = plan.routes[key] || { mode: 'auto', waypoints: [], hidden: false };
  plotFrame.savePlan({ ...plan, routes: { ...plan.routes, [key]: { ...current, ...patch } } });
}
const toggleCableHidden = (row) => updateRoute(row.key, { hidden: !row.hidden });
function startReroute(row) {
  cancelDrawWay();
  cancelAudience();
  plotRigging.cancel();
  rerouteKey.value = row.key;
  updateRoute(row.key, { mode: 'manual', waypoints: row.requestedMode === 'manual' ? row.waypoints : [] });
}
function resetRoute(row) {
  updateRoute(row.key, { mode: 'auto', waypoints: [] });
  if (rerouteKey.value === row.key) rerouteKey.value = null;
}
function addWaypoint(cm) {
  if (!rerouteKey.value) return;
  updateRoute(rerouteKey.value, { mode: 'manual', waypoints: [...rerouteWaypoints.value, cm] });
}
function undoWaypoint() {
  if (!rerouteKey.value) return;
  updateRoute(rerouteKey.value, { mode: 'manual', waypoints: rerouteWaypoints.value.slice(0, -1) });
}
const saveCableSettings = (patch) => {
  const plan = plotFrame.cablePlan.value;
  plotFrame.savePlan({ ...plan, settings: { ...plan.settings, ...patch } });
};
const jobDialog = ref(false);
// Start a new job from an earlier one (#381): "Copy job" in the header, and for the job a Stockwire
// deeplink just made, "Start from an earlier job" while nobody has changed it. The server decides
// (GET /fillable, api audio/job_copy.py `untouched`: the Stockwire setup's own history entries
// don't count), and is asked again whenever the job's history changes.
const copyJobOpen = ref(false);
const fillOpen = ref(false);
const fillable = ref(false);
const canFillFromEarlier = computed(() => !!job.value?.stockwire_job_id && auth.canEdit && fillable.value);
async function checkUntouched() {
  if (!job.value?.stockwire_job_id || !auth.canEdit) return;
  try {
    const { data } = await api.get(`/jobs/${jobId}/fillable`);
    fillable.value = !!data.fillable;
  } catch {
    fillable.value = false;
  }
}
watch(
  () => history.entries.length,
  () => {
    if (fillable.value) checkUntouched();
  },
);
// the page reloads itself on the job.filled event (useWorkspaceEvents); this one is for a socket
// that was down at the time
function onFilled() {
  fillable.value = false;
  onHistoryRestore();
}
const stockwireStore = useStockwireStore();

async function trashJob() {
  trashingSelf = true;
  try {
    await api.delete(`/jobs/${jobId}`);
  } catch (err) {
    trashingSelf = false;
    $q.notify({ type: 'negative', message: apiErrorText(err) });
    return;
  }
  $q.notify({ type: 'positive', message: t('jobs.trash.moved', { title: job.value?.title || '' }) });
  await router.replace('/');
}

async function reloadJob() {
  try {
    job.value = (await api.get(`/jobs/${jobId}`)).data;
    await plotFrame.load();
  } catch {
    /* the header keeps what it had */
  }
}

// The tab is opened first and pointed at the link once it is known: a window opened after the
// wait would be blocked as a popup by iOS Safari and installed apps.
async function openInStockwire() {
  const tab = window.open('', '_blank');
  try {
    const url = await stockwireStore.jobDeeplink(jobId);
    if (tab) tab.location.href = url;
    else window.location.href = url;
  } catch (err) {
    tab?.close();
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
const stagePlot = useStagePlotStore();
const objectLabel = (object) => (object.labelKey ? t(object.labelKey, object.label || object.type) : object.label);

async function stageVenueSaved() {
  await plotFrame.load();
  fitCanvas();
}

// Channel templates (issue #323). An item whose type has a template (a drum kit, a mic, a DI, a
// performer ...) asks which channels it brings before it is made: `askChannels` opens the place
// dialog and resolves with the place endpoint's `{ list_id, channels, template }`, with `null` for
// "add it without channels" (no template, "No channels", or the templates could not be read), or
// with CANCELLED when the user closed the dialog (then nothing is added).
const CANCELLED = Symbol('cancelled');
const templates = useChannelTemplatesStore();
const placeAsk = ref({ open: false, itemType: '', itemName: '', variant: null, listId: null });
// the list the last item went into, per job, so the next one defaults to it
const placeListKey = `sw_place_list_${jobId}`;
let placeResolve = null;
async function askChannels(itemType, itemName, variant = null) {
  try {
    await templates.ensureLoaded();
  } catch {
    return null;
  }
  if (!templates.item(itemType)) return null;
  let listId = null;
  try {
    listId = localStorage.getItem(placeListKey);
  } catch {
    /* storage unavailable */
  }
  placeResolve?.(CANCELLED);
  const answer = await new Promise((resolve) => {
    placeResolve = resolve;
    placeAsk.value = { open: true, itemType, itemName, variant, listId };
  });
  if (answer === CANCELLED || answer === null) return CANCELLED;
  // channels already in the list that the item takes as well (see linkExisting)
  const existing = answer.existing || [];
  // a choir's headcount, set on the new item (choir_count)
  const extra = { ...(existing.length ? { existing } : {}), ...(answer.singers ? { singers: answer.singers } : {}) };
  if (!answer.channels.length) return Object.keys(extra).length ? extra : null;
  try {
    if (answer.listId) localStorage.setItem(placeListKey, answer.listId);
  } catch {
    /* storage unavailable */
  }
  return {
    list_id: answer.listId,
    channels: answer.channels,
    template: { item_type: itemType, variant_id: answer.variantId },
    ...extra,
  };
}
// askChannels' answer split into what the place endpoint takes (null = no new channels) and the
// free channels to link afterwards
function splitPlace(place) {
  if (!place || place === CANCELLED) return [place, [], null];
  const { existing = [], singers = null, ...rest } = place;
  return [rest.channels?.length ? rest : null, existing, singers];
}
// Tie channels already in the list to an item, after its own: the same write as "Link an existing
// channel" in the inspector (realtime through the graph like any link)
async function linkExisting(elementId, existing) {
  if (!existing.length) return;
  const element = stagePlot.elements.find((e) => String(e.id) === String(elementId));
  const own = (element?.linked_channel_ids || []).map(String);
  const ids = [...own, ...existing.map(String).filter((id) => !own.includes(id))];
  await stagePlot.updateElement(jobId, elementId, { linked_channel_ids: ids });
}
// "Patch these N channels…" (#333): once the add dialog has made channels, offer to ripple-patch
// them from the nearest patched channel before them (see placedRipple). Offered in a toast with
// one button, so adding an item is never held up by it; nothing is patched without the dialog.
const placedPatch = ref(null);
const placedPatchOpen = ref(false);
const rippleRowOf = (node) => ({
  id: legacyId(node),
  number: Number(node.attributes?.channel_number) || 0,
  label: `${node.attributes?.channel_number ?? '–'} ${node.name || ''}`.trim(),
});
const placedOffer = (placed) => {
  const found = placedRipple(placed, graph.devices, legacyId);
  return found
    ? {
        list: found.list,
        template: rippleRowOf(found.template),
        rows: found.channels.map(rippleRowOf),
        rowIds: found.rowIds,
      }
    : null;
};
watch(
  () => graph.lastPlaced,
  (placed) => {
    const offer = placedOffer(placed);
    if (!offer) return;
    const count = offer.rowIds.length;
    $q.notify({
      message: t('ripple.placedOffer', { count, name: offer.template.label }, count),
      timeout: 15000,
      actions: [
        {
          label: t('ripple.patchThese', { count }, count),
          color: 'white',
          noCaps: true,
          'data-testid': 'ripple-placed-offer',
          // worked out again on the graph as it is now: the item may have been deleted or its
          // channels patched while the toast was up
          handler: () => {
            const now = placedOffer(placed);
            if (!now) return;
            placedPatch.value = now;
            placedPatchOpen.value = true;
          },
        },
      ],
    });
  },
);

function placeAnswered(answer) {
  const resolve = placeResolve;
  placeResolve = null;
  resolve?.(answer ?? CANCELLED);
}

// "Add channels from template…" in the inspector (issue #325): the same dialog as adding an item,
// on the item's own variant, and the picked channels are appended to the item in one request.
async function addChannelsFromTemplate(device) {
  if (device?.kind !== 'plot_element') return;
  const itemType = device.attributes?.element_type || device.attributes?.preset_id;
  const [place, existing] = splitPlace(
    await askChannels(itemType, device.name, device.attributes?.channel_template?.variant_id),
  );
  if ((!place && !existing.length) || place === CANCELLED) return;
  try {
    if (place) await graph.placeItem(jobId, { ...place, element_id: legacyId(device) });
    await linkExisting(legacyId(device), existing);
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A plot object (performer, table, riser, ...) is a plot element: it has a position and size and
// can be linked to a channel or device, but it is not gear. It is placed in the middle of the stage.
// Gear on the plot (speakers, cameras, projectors, lights, mixers ...) is an element linked to a
// device: an unplaced device of the type is taken, else one is made for types that need it. A
// speaker also gets the coverage it throws, which feeds the sound coverage layer.
async function addGearElement(gear) {
  const centre = stageCentre(plotFrame.frame.value, Math.max(gear.w, gear.h));
  // a mic or DI asks for its channel(s) first; closing the dialog adds nothing
  const [place, existing] = splitPlace(await askChannels(gear.type, objectLabel(gear)));
  if (place === CANCELLED) return;
  try {
    const placed = new Set(stagePlot.elements.map((e) => e.linked_device_id).filter(Boolean));
    // `reuse: false` kinds (several share the generic `other` type) always get a device of their own
    let device = gear.deviceType && gear.reuse !== false
      ? graph.devices.find((d) => d.kind === gear.deviceType && d.legacy_ref?.startsWith('device:') && !placed.has(legacyId(d)))
      : null;
    if (!device && gear.createDevice) {
      const count = graph.devices.filter((d) => d.kind === gear.deviceType).length;
      device = await graph.createAudioDevice(jobId, {
        name: `${objectLabel(gear)} ${count + 1}`,
        device_type: gear.deviceType,
      });
    }
    const created = await stagePlot.createElement(jobId, {
      element_type: gear.type,
      label: device?.name || objectLabel(gear),
      position_x: centre.x,
      position_y: centre.y,
      rotation: gear.rotation ?? 0,
      width_cm: gear.w,
      depth_cm: gear.h,
      linked_device_id: device ? legacyId(device) : null,
      stack_order: nextStackOrder(),
      ...(gear.coverageAngle ? { coverage_angle_h: gear.coverageAngle, coverage_distance_m: gear.coverageDistance } : {}),
    }, place);
    await linkExisting(created.id, existing);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A Stockwire catalog device (e.g. a DXS15 in the "Speakers" category) is gear with no plot
// presence, so the acoustic model cannot see it. Converting it makes a speaker element linked to
// the device: the element carries the classification and any data the user filled in, while the
// server reads the rest from the device's Stockwire product.
const convertOpen = ref(false);
const convertDevice = ref(null);
function openSpeakerConvert(device) {
  convertDevice.value = device;
  convertOpen.value = true;
}

async function convertSpeaker(payload) {
  const device = convertDevice.value;
  if (!device) return;
  const { element_type, ...specs } = payload;
  const gear = objectType(element_type) || {};
  const centre = stageCentre(plotFrame.frame.value, Math.max(gear.w || 60, gear.h || 60));
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type,
      label: device.name,
      // keep where the device already is on the plan, its turn and size; only fill in what is missing
      ...convertedElementPlacement(device, gear, centre),
      linked_device_id: legacyId(device),
      ...specs,
    });
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
    await plotFrame.loadCoverage();
    // close only on success: a failed save leaves the dialog open with the entered values
    convertOpen.value = false;
    convertDevice.value = null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

async function addObject(object) {
  const centre = stageCentre(plotFrame.frame.value, Math.max(object.w, object.h));
  // a performer brings a vocal channel by default (its template); other objects have none
  const [place, existing, singers] = splitPlace(await askChannels(object.type, objectLabel(object)));
  if (place === CANCELLED) return;
  // a choir is sized for its headcount (choirLayout): up to about 12 a row, 55 cm a singer
  const choir = singers ? choirLayout(singers) : null;
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type: object.type,
      label: objectLabel(object),
      position_x: choir ? Math.round(centre.x + object.w / 2 - choir.width / 2) : centre.x,
      position_y: choir ? Math.round(centre.y + object.h / 2 - choir.depth / 2) : centre.y,
      width_cm: choir?.width ?? object.w,
      depth_cm: choir?.depth ?? object.h,
      stack_order: nextStackOrder(),
    }, place);
    if (choir) {
      const node = stagePlot.nodeOf(created.id);
      if (node) await graph.updateDevice(jobId, node.id, { attributes: { choir_count: singers, choir_rows: choir.rows } });
    }
    await linkExisting(created.id, existing);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// "Add to stage plot" on the mic plan's people (Samuel, 2026-12-25: nothing is made on its own, one
// button adds everyone who is not on the plot yet): one Performer per person, tied to them
// (attributes.micplan_person) and named as the plan spells them, in a row across the middle of the
// stage, 90 cm apart. One batch write, so it is one undo step and reaches co-editors as upserts.
async function addPeopleToPlot(listId, people) {
  if (!people.length) return;
  const frame = plotFrame.frame.value;
  const gap = 90;
  const size = 60;
  const left = Math.round(frame.stageW / 2 - ((people.length - 1) * gap) / 2 - size / 2);
  const y = Math.round(frame.stageH / 2 - size / 2);
  const order = nextStackOrder();
  const bodies = people.map((p, i) => {
    const { node } = splitElementChanges({
      element_type: 'performer',
      label: p.display,
      position_x: left + i * gap,
      position_y: y,
      width_cm: size,
      depth_cm: size,
      stack_order: order + i,
    });
    return {
      domain: 'other',
      kind: 'plot_element',
      name: p.display,
      canvas_x_cm: 0,
      canvas_y_cm: 0,
      canvas_rotation: 0,
      ...node,
      attributes: { ...node.attributes, micplan_person: { list_id: String(listId), key: p.key, name: p.display } },
    };
  });
  try {
    await graph.createDevices(jobId, bodies);
    $q.notify({ type: 'positive', message: t('micplan.addedToPlot', { n: people.length }, people.length) });
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}
provide('micplanAddToPlot', addPeopleToPlot);

const OUTLET_ICON = stagePlotIcon('outlet');

// A preset instance stores only its id plus overrides; the definition (icon, default colour and
// size) stays in the catalogue, so editing this item never changes any other one. New items go on
// top of the current stack so a laptop placed "on" a desk is visible immediately.
const nextStackOrder = () =>
  Math.max(0, ...graph.devices.map((d) => Number(d.attributes?.stack_order) || 0)) + 1;

async function addPreset(p) {
  // the outlet is a real venue outlet (power management), not a plot item
  if (p.id === OUTLET_PRESET_ID) return addOutletOnMap();
  const centre = stageCentre(plotFrame.frame.value, Math.max(p.w, p.h));
  const [place, existing] = splitPlace(await askChannels(p.id, t(p.labelKey)));
  if (place === CANCELLED) return;
  try {
    const created = await stagePlot.createElement(jobId, {
      element_type: p.id,
      preset_id: p.id,
      label: t(p.labelKey),
      position_x: centre.x,
      position_y: centre.y,
      rotation: p.rotation,
      width_cm: p.w,
      depth_cm: p.h,
      color: presetColor(p),
      directional: p.directional,
      scale: 1,
      stack_order: nextStackOrder(),
    }, place);
    await linkExisting(created.id, existing);
    graph.selectedDeviceId = stagePlot.nodeOf(created.id)?.id || null;
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// Import brings in what was made elsewhere: today a fixture patch (CSV, or an MVR export from
// Capture, MA, Vectorworks or WYSIWYG). Fixtures land in the lights editor like added ones.
async function importFixturesFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  importing.value = true;
  try {
    const result = await graph.importFixtures(jobId, file);
    $q.notify({
      type: result.errors?.length ? 'warning' : 'positive',
      message: result.errors?.length
        ? `${t('workspace.imported', { n: result.created })} ${t('workspace.importSkipped', { n: result.errors.length, why: result.errors.slice(0, 3).map((e) => e.message || e.error || e).join('; ') })}`
        : t('workspace.imported', { n: result.created }),
    });
    scheduleChecks();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  } finally {
    importing.value = false;
  }
}

function startBaseImport(kind) {
  baseImportKind.value = kind;
  baseImportListId.value = channelListOptions.value[0]?.value || null;
  baseImportFile.value = null;
  existingBaseFiles.value = [];
  baseImportOpen.value = true;
  loadExistingBase();
}

function onBaseFile(event) {
  baseImportFile.value = event.target.files?.[0] || null;
  event.target.value = '';
}

async function loadExistingBase() {
  if (!baseImportListId.value) {
    existingBaseFiles.value = [];
    return;
  }
  try {
    existingBaseFiles.value = await graph.listBaseFiles(baseImportListId.value);
  } catch {
    existingBaseFiles.value = [];
  }
}

async function uploadBaseFile() {
  if (!baseImportListId.value || !baseImportFile.value) return;
  baseUploading.value = true;
  try {
    await graph.uploadBaseFile(baseImportListId.value, baseImportKind.value, baseImportFile.value);
    $q.notify({ type: 'positive', message: t('workspace.baseImported') });
    baseImportOpen.value = false;
    await loadExistingBase();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    baseUploading.value = false;
  }
}

async function removeBaseFile(kind) {
  if (!baseImportListId.value) return;
  try {
    await graph.deleteBaseFile(baseImportListId.value, kind);
    await loadExistingBase();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function startWwbImport() {
  wwbListId.value = wwbListId.value || channelListOptions.value[0]?.value || null;
  if (!wwbListId.value) {
    $q.notify({ type: 'warning', message: t('workspace.noChannelList') });
    return;
  }
  wwbPickOpen.value = true;
}

function chooseWwbFile() {
  wwbFileInput.value?.click();
}

async function onWwbFile(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file || !wwbListId.value) return;
  wwbImporting.value = true;
  try {
    const data = await graph.parseWwb(wwbListId.value, file);
    wwbParseRows.value = data.rows;
    wwbParseChannels.value = data.channels;
    wwbParseFile.value = file;
    wwbMapping.value = data.rows.map((row) => ({
      row: row.index,
      channelId: row.suggested_channel_id || null,
    }));
    wwbPickOpen.value = false;
    wwbParseOpen.value = true;
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('channels.wwbParseFailed')) });
  } finally {
    wwbImporting.value = false;
  }
}

function wwbChannelOptions(rowIndex) {
  const taken = new Set(
    wwbMapping.value.filter((item, i) => i !== rowIndex && item.channelId).map((item) => item.channelId)
  );
  return wwbParseChannels.value.map((channel) => ({
    value: channel.id,
    label: `#${channel.channel_number} ${channel.source_label || channel.wireless_pack || t('channels.channel')}`,
    disable: taken.has(channel.id),
  }));
}

const wwbRowHint = (row) =>
  row.wireless_frequency_mhz != null
    ? `${t('channels.wwbMapFrequency')} ${row.wireless_frequency_mhz} MHz`
    : '';
const wwbRowGroup = (row) =>
  row.wireless_group && row.wireless_channel ? `${row.wireless_group}/${row.wireless_channel}` : '';

async function confirmWwbImport() {
  if (!wwbParseFile.value || !wwbListId.value) return;
  wwbImporting.value = true;
  try {
    const mapping = wwbMapping.value
      .filter((item) => item.channelId)
      .map((item) => ({ row: item.row, channel_id: item.channelId }));
    const data = await graph.importWwb(wwbListId.value, wwbParseFile.value, mapping);
    const parts = [
      t('channels.wwbImportedUpdated', { count: data.updated, total: data.rows }),
    ];
    if (data.unmatched?.length) {
      parts.push(t('channels.wwbImportUnmatched', { count: data.unmatched.length }));
    }
    $q.notify({ type: 'positive', message: parts.join(' · ') });
    wwbParseOpen.value = false;
    graph.fetchGraph(jobId);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    wwbImporting.value = false;
    wwbParseFile.value = null;
  }
}

async function requestBooking(device) {
  try {
    await graph.requestStockwireBooking(jobId, device.id);
    $q.notify({ type: 'positive', message: t('workspace.requestSent', { name: device.name }) });
  } catch (err) {
    const message =
      err.response?.status === 409
        ? t('workspace.requestNoJob')
        : `${t('workspace.requestFailed')}: ${errorText(err)}`;
    $q.notify({ type: 'negative', message });
  }
}

// Copy a placeable object (gear, stage plot element) next to the original and select the copy. The
// create goes through the same batch route as adding gear, so the copy is realtime-synced to other
// clients like any new device.
// A plot item with a channel template asks like an add, starting on the original's variant: the copy
// is a second set of inputs (its own new or empty channels), never the original's channels.
async function duplicateDevice(device) {
  if (!device || isVirtual(device)) return;
  const body = duplicateDevicePayload(device, t('workspace.duplicateName', { name: device.name }));
  let place = null;
  let existing = [];
  if (device.kind === 'plot_element') {
    const itemType = device.attributes?.element_type || device.attributes?.preset_id;
    [place, existing] = splitPlace(
      await askChannels(itemType, device.name, device.attributes?.channel_template?.variant_id),
    );
    if (place === CANCELLED) return;
    // a copy with no channels has no variant (the place endpoint sets it when channels are made)
    if (!place) delete body.attributes.channel_template;
  }
  try {
    const created = place
      ? await graph.placeItem(jobId, { ...place, element: body })
      : (await graph.createDevices(jobId, [body]))[0];
    await linkExisting(legacyId(created), existing);
    graph.selectedDeviceId = created.id;
    scheduleChecks();
  } catch (err) {
    $q.notify({ type: 'negative', message: errorText(err) });
  }
}

// A plot item with channels asks what happens to them (issue #323): delete them too (the default:
// the item brought them) or keep them in the list, on no item. Either way it is one request.
function removeDevice(device) {
  const owned = device.kind === 'plot_element' ? elementChannelIds(device.attributes) : [];
  const count = owned.length
    ? graph.devices.filter((d) => d.kind === 'channel' && owned.includes(legacyId(d))).length
    : 0;
  const title = t('workspace.remove');
  const question = count
    ? prompt({
        title,
        message: t('placeItem.deleteQuestion', { name: device.name, n: count }),
        options: [
          { label: t('placeItem.deleteChannels'), value: 'delete' },
          { label: t('placeItem.keepChannels'), value: 'keep' },
        ],
        initial: 'delete',
        okLabel: title,
        danger: true,
      })
    : confirm({ title, message: device.name, okLabel: title, danger: true });
  question.onOk(async (choice) => {
    try {
      await graph.deleteDevice(jobId, device.id, { channels: count ? choice : 'keep' });
      graph.selectedDeviceId = null;
      scheduleChecks();
    } catch (err) {
      if (!isRevisionConflict(err)) {
        $q.notify({ type: 'negative', message: t('workspace.removeFail') });
      }
    }
  });
}

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true);
  window.removeEventListener('keyup', onKey, true);
  window.removeEventListener('blur', releaseSpace);
});

watch(
  () => graph.edges.length,
  () => scheduleChecks(),
);

// The acoustics dialog needs the level result (its summary) while it is open, even with the layer
// off; its sub coupling follows where the subs stand.
const acousticsOpen = ref(false);
watch(acousticsOpen, (open) => {
  plotFrame.needCoverage.value = open;
});
const acousticsPlotKey = computed(() =>
  graph.devices
    .filter((d) => d.attributes?.element_type === 'speaker_sub')
    .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_elevation_cm, d.size_z_cm, d.canvas_pitch, d.canvas_roll].join(':'))
    .join('|'),
);

// Coverage comes from the placed speakers and cameras, so it is recomputed when they change.
let coverageTimer = null;
watch(
  () =>
    graph.devices
      .filter((d) => d.canvas_x_cm != null)
      .map((d) => [d.id, d.canvas_x_cm, d.canvas_y_cm, d.canvas_rotation, d.revision].join(':'))
      .join('|'),
  () => {
    clearTimeout(coverageTimer);
    coverageTimer = setTimeout(() => {
      plotFrame.loadCoverage();
      plotFrame.loadCameraSpecs();
    }, 400);
  },
);

// fetchGraph reports its own failure in graph.error (shown as a banner with a retry); the stage
// frame reports its own too.
async function loadWorkspace() {
  await Promise.all([graph.fetchGraph(jobId), plotFrame.load()]);
}

onMounted(async () => {
  // capture phase: Quasar buttons stop Space from bubbling when one has focus
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('keyup', onKey, true);
  window.addEventListener('blur', releaseSpace);
  try {
    const { data } = await api.get(`/jobs/${jobId}`);
    job.value = data;
  } catch (err) {
    $q.notify({ type: 'warning', message: `${t('workspace.jobLoadFailed')}: ${errorText(err)}` });
  }
  refreshFromStockwire();
  checkUntouched();
  // ?view= opens a mode directly (the old page URLs redirect here with it); otherwise the mode
  // this browser used last
  const wanted = modeTabs.value.find((m) => m.value === route.query.view)?.value;
  try {
    graph.setMode(wanted || localStorage.getItem(modeKey) || 'canvas');
  } catch {
    graph.setMode(wanted || 'canvas');
  }
  graph.selectedDeviceId = null;
  await loadWorkspace();
  fitCanvas();
  scheduleChecks();
  socket.connect();
  // Offline show-day reading (issue #380): count this as opened (the "last 5 opened" rule) and,
  // online, fetch the read screens in the background so the copy is complete for show day.
  if (!offline.active) {
    noteJobOpened(jobId)
      .then(() => warmJob(api, jobId))
      .catch((err) => console.warn('[offline]', err));
  }
});

// The template pieces in components/workspace/ read these (#378); a name their markup uses must
// be listed here, and so must the refs their template refs fill (ref="..."): a ref that is not
// injected only fills the piece's own $refs and the page's ref stays null.
provide(WORKSPACE_PAGE, {
  GEAR_ELEMENTS,
  OBJECT_TYPES,
  OUTLET_ICON,
  PRESET_CATEGORIES,
  acousticsOpen,
  addGearElement,
  addObject,
  addOutletOnMap,
  addPreset,
  addWaypoint,
  addablePresetsByCategory,
  audiencePoints,
  audiencePointsOpen,
  auth,
  availabilityOpen,
  baseFileAccept,
  baseFileInput,
  baseImportFile,
  baseImportKind,
  baseImportListId,
  baseImportOpen,
  baseUploading,
  cableAnchors,
  cancelAudience,
  canvasDevices,
  powerLayer,
  plotRigging,
  canvasEdges,
  catalogOpen,
  channelInfo,
  channelListOptions,
  chooseWwbFile,
  confirmWwbImport,
  connectDevices,
  connectMode,
  deviceHints,
  deviceScale,
  drawPoints,
  drawingAudience,
  drawingWay,
  existingBaseFiles,
  exportList,
  finishAudience,
  fitCanvas,
  formatEventDate,
  graph,
  handTool,
  importFixturesFile,
  importInput,
  job,
  jobDialog,
  copyJobOpen,
  jobId,
  labelsDialog,
  live,
  loadExistingBase,
  loadPlugins,
  move,
  moveOutlet,
  objectLabel,
  onBaseFile,
  onCanvasResize,
  onHistoryRestore,
  onWwbFile,
  openInStockwire,
  pan,
  placeGear,
  plotFrame,
  plotSurfaces,
  plugins,
  removeBaseFile,
  reportDialog,
  rerouteKey,
  rerouteRow,
  rerouteWaypoints,
  resetRoute,
  router,
  saveAudience,
  saveAudienceToVenue,
  select,
  selectOutlet,
  selection,
  shareOpen,
  spaceHeld,
  specsBusy,
  stagePlotIcon,
  stageVenueOpen,
  startAudience,
  startBaseImport,
  startWwbImport,
  stockwireStore,
  t,
  undoWaypoint,
  unplacedGear,
  updateFromStockwire,
  uploadBaseFile,
  viewShapes,
  viewer3dOpen,
  visibleCableRows,
  workspaceCanvas,
  wwbChannelOptions,
  wwbFileInput,
  wwbImporting,
  wwbListId,
  wwbMapping,
  wwbParseChannels,
  wwbParseOpen,
  wwbParseRows,
  wwbPickOpen,
  wwbRowGroup,
  wwbRowHint,
  zoom,
  zoomInStep,
  zoomOutStep,
});
</script>

<style scoped>
.inspector-sticky {
  position: sticky;
  top: 8px;
  max-height: calc(100vh - 16px);
  overflow-y: auto;
}
</style>
