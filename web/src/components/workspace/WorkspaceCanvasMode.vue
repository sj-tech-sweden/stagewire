<template>
  <div
    class="column items-stretch"
  >
    <!-- One toolbar row (review 2026-12-23, layout picked by Samuel): how the mouse works (select,
         hand, connect), zoom, everything you can add, everything you can show, the stage and gear
         size, then the two big views. Before, ~20 buttons wrapped into two rows that mixed tools,
         add actions and layer switches, with "Rigging" in it twice. -->
    <div
      class="row items-center q-gutter-xs q-mb-xs canvas-toolbar"
      data-testid="canvas-toolbar"
    >
      <q-btn-toggle
        v-model="pointerMode"
        data-view-ok
        dense
        no-caps
        clearable
        toggle-color="primary"
        data-testid="pointer-mode"
        :options="pointerModes"
      />
      <q-btn
        dense
        icon="remove"
        aria-label="zoom out"
        @click="zoom = zoomOutStep(zoom)"
      />
      <q-btn
        dense
        icon="add"
        aria-label="zoom in"
        @click="zoom = zoomInStep(zoom)"
      />
      <q-btn
        dense
        icon="fit_screen"
        aria-label="fit"
        data-testid="canvas-fit"
        @click="fitCanvas"
      />
      <q-separator
        vertical
        class="q-mx-xs"
      />
      <q-btn-dropdown
        dense
        no-caps
        color="primary"
        icon="add_circle"
        :label="t('workspace.addMenu')"
        data-testid="add-menu"
      >
        <q-list style="min-width: 220px">
          <q-item
            clickable
            data-edit
            data-testid="add-gear-element"
          >
            <q-item-section avatar>
              <q-icon name="speaker" />
            </q-item-section>
            <q-item-section>{{ t('workspace.addMenuGear') }}</q-item-section>
            <q-item-section side>
              <q-icon name="chevron_right" />
            </q-item-section>
            <q-menu
              :anchor="compact ? 'bottom start' : 'top end'"
              self="top start"
            >
              <q-list style="max-height: 60vh; min-width: 240px">
                <template
                  v-for="group in ['audio', 'video', 'lighting']"
                  :key="group"
                >
                  <q-item-label header>
                    {{ t(`workspace.gearGroup.${group}`) }}
                  </q-item-label>
                  <q-item
                    v-for="gear in GEAR_ELEMENTS.filter((g) => g.group === group)"
                    :key="gear.type"
                    v-close-popup="-1"
                    clickable
                    :data-testid="`add-gear-${gear.type}`"
                    @click="addGearElement(gear)"
                  >
                    <q-item-section avatar>
                      <StagePlotIcon
                        v-if="gear.iconId"
                        :path="stagePlotIcon(gear.iconId)"
                        :color="gear.color"
                        :size="22"
                      />
                      <q-icon
                        v-else
                        :name="gear.icon"
                        :style="{ color: gear.color }"
                      />
                    </q-item-section>
                    <q-item-section>{{ objectLabel(gear) }}</q-item-section>
                  </q-item>
                </template>
              </q-list>
            </q-menu>
          </q-item>
          <q-item
            clickable
            data-edit
            data-testid="add-object"
          >
            <q-item-section avatar>
              <q-icon name="category" />
            </q-item-section>
            <q-item-section>{{ t('workspace.addMenuObject') }}</q-item-section>
            <q-item-section side>
              <q-icon name="chevron_right" />
            </q-item-section>
            <!-- Built-in presets grouped by category, then the original basic shapes. The
                 list scrolls so all categories stay reachable on a tablet or phone. -->
            <q-menu
              :anchor="compact ? 'bottom start' : 'top end'"
              self="top start"
            >
              <q-list style="max-height: 60vh; min-width: 240px">
                <template
                  v-for="category in PRESET_CATEGORIES"
                  :key="category.id"
                >
                  <q-item-label header>
                    {{ t(category.labelKey) }}
                  </q-item-label>
                  <q-item
                    v-for="preset in addablePresetsByCategory(category.id)"
                    :key="preset.id"
                    v-close-popup="-1"
                    clickable
                    :data-testid="`add-preset-${preset.id}`"
                    @click="addPreset(preset)"
                  >
                    <q-item-section avatar>
                      <StagePlotIcon
                        :path="preset.icon"
                        :color="category.color"
                      />
                    </q-item-section>
                    <q-item-section>{{ t(preset.labelKey) }}</q-item-section>
                  </q-item>
                </template>
                <q-item-label header>
                  {{ t('workspace.basicObjects') }}
                </q-item-label>
                <q-item
                  v-for="object in OBJECT_TYPES"
                  :key="object.type"
                  v-close-popup="-1"
                  clickable
                  :data-testid="`add-object-${object.type}`"
                  @click="addObject(object)"
                >
                  <q-item-section avatar>
                    <q-icon
                      :name="object.icon"
                      :style="{ color: object.color }"
                    />
                  </q-item-section>
                  <q-item-section>{{ objectLabel(object) }}</q-item-section>
                </q-item>
              </q-list>
            </q-menu>
          </q-item>
          <q-item
            v-close-popup
            clickable
            data-edit
            data-testid="add-outlet-map"
            @click="addOutletOnMap"
          >
            <q-item-section avatar>
              <q-icon name="add_location_alt" />
            </q-item-section>
            <q-item-section>{{ t('workspace.addMenuOutlet') }}</q-item-section>
          </q-item>
          <!-- trusses and hang points (#383), drawn like a cableway: a truss takes two clicks (its
               ends), a hang point one -->
          <q-item
            v-close-popup
            clickable
            data-edit
            data-testid="rig-draw-truss"
            @click="plotRigging.start(null, 'line')"
          >
            <q-item-section avatar>
              <q-icon name="linear_scale" />
            </q-item-section>
            <q-item-section>{{ t('workspace.riggingDrawTruss') }}</q-item-section>
          </q-item>
          <q-item
            v-close-popup
            clickable
            data-edit
            data-testid="rig-place-point"
            @click="plotRigging.start(null, 'point')"
          >
            <q-item-section avatar>
              <q-icon name="adjust" />
            </q-item-section>
            <q-item-section>{{ t('workspace.riggingPlacePoint') }}</q-item-section>
          </q-item>
          <q-separator />
          <q-item-label header>
            {{ t('stagePlot.audienceDraw') }}
          </q-item-label>
          <q-item
            v-close-popup
            clickable
            data-testid="audience-draw"
            @click="startAudience"
          >
            <q-item-section avatar>
              <q-icon name="groups" />
            </q-item-section>
            <q-item-section>{{ t('workspace.addMenuAudienceDraw') }}</q-item-section>
          </q-item>
          <q-item
            v-close-popup
            clickable
            data-testid="audience-edit-points"
            @click="audiencePointsOpen = true"
          >
            <q-item-section avatar>
              <q-icon name="edit_location_alt" />
            </q-item-section>
            <q-item-section>{{ t('stagePlot.audienceEditPoints') }}</q-item-section>
          </q-item>
          <q-item
            v-if="plotFrame.frame.value.audience.length"
            v-close-popup
            clickable
            data-testid="audience-clear"
            @click="saveAudience([])"
          >
            <q-item-section avatar>
              <q-icon name="delete_outline" />
            </q-item-section>
            <q-item-section>{{ t('stagePlot.audienceClear') }}</q-item-section>
          </q-item>
          <q-item
            v-if="plotFrame.frame.value.audience.length && plotFrame.job.value?.venue_id"
            v-close-popup
            clickable
            data-testid="audience-save-venue"
            @click="saveAudienceToVenue"
          >
            <q-item-section avatar>
              <q-icon name="save" />
            </q-item-section>
            <q-item-section>{{ t('stagePlot.audienceSaveVenue') }}</q-item-section>
          </q-item>
        </q-list>
      </q-btn-dropdown>
      <!-- every on/off overlay in one place; the ones that are on show as chips under the toolbar -->
      <q-btn-dropdown
        dense
        no-caps
        icon="visibility"
        :label="t('workspace.showMenu')"
        data-testid="show-menu"
      >
        <template #label>
          <q-badge
            v-if="activeOverlays.length"
            color="primary"
            rounded
            class="q-ml-xs"
            data-testid="show-menu-count"
          >
            {{ activeOverlays.length }}
          </q-badge>
        </template>
        <q-list
          data-view-ok
          dense
          class="q-py-xs"
          style="min-width: 220px"
        >
          <template
            v-for="group in OVERLAY_GROUPS"
            :key="group.key"
          >
            <q-item-label header>
              {{ t(group.label) }}
            </q-item-label>
            <q-item
              v-for="overlay in overlaysIn(group.key)"
              :key="overlay.key"
            >
              <q-checkbox
                v-model="plotFrame.show[overlay.key].value"
                dense
                :label="t(overlay.label)"
                :data-testid="overlay.testid"
              />
            </q-item>
          </template>
        </q-list>
      </q-btn-dropdown>
      <q-separator
        vertical
        class="q-mx-xs"
      />
      <q-btn
        dense
        no-caps
        icon="crop_free"
        :label="compact ? undefined : t('workspace.stageVenue')"
        :aria-label="t('workspace.stageVenue')"
        data-testid="edit-stage-venue"
        @click="stageVenueOpen = true"
      />
      <q-btn-dropdown
        dense
        no-caps
        icon="aspect_ratio"
        :label="compact ? undefined : t('workspace.gearSize')"
        :aria-label="t('workspace.gearSize')"
        data-testid="gear-size-menu"
      >
        <div class="q-pa-md">
          <q-slider
            v-model="deviceScale"
            :min="0.4"
            :max="3"
            :step="0.1"
            style="width: 180px"
            label
            data-testid="gear-size"
          />
        </div>
      </q-btn-dropdown>
      <q-space v-if="!compact" />
      <q-btn
        dense
        no-caps
        icon="tune"
        :label="compact ? undefined : t('acoustics.open')"
        :aria-label="t('acoustics.open')"
        data-testid="open-acoustics"
        @click="acousticsOpen = true"
      />
      <q-btn
        dense
        no-caps
        icon="view_in_ar"
        :label="compact ? undefined : t('placement.view3d')"
        :aria-label="t('placement.view3d')"
        data-testid="open-3d"
        @click="viewer3dOpen = true"
      />
    </div>
    <div
      v-if="activeOverlays.length || coverageStats || modeStats"
      class="row items-center q-gutter-xs q-mb-xs"
      data-testid="active-overlays"
    >
      <span class="text-caption text-grey-6">{{ t('workspace.showingOverlays') }}</span>
      <q-chip
        v-for="overlay in activeOverlays"
        :key="overlay.key"
        dense
        removable
        color="primary"
        text-color="white"
        :data-testid="`overlay-chip-${overlay.key}`"
        @remove="plotFrame.show[overlay.key].value = false"
      >
        {{ t(overlay.label) }}
      </q-chip>
      <q-chip
        v-if="modeStats"
        dense
        square
        data-testid="mode-stats"
      >
        {{ modeStats }}
      </q-chip>
      <q-chip
        v-if="coverageStats"
        dense
        square
        data-testid="coverage-stats"
      >
        {{ coverageStats }}
      </q-chip>
    </div>
    <div
      v-if="rerouteRow"
      class="row items-center q-gutter-xs q-mb-xs"
      data-testid="reroute-bar"
    >
      <span class="text-caption text-grey-6">{{ t('cables.rerouteHint', { name: 'C' + rerouteRow.index }) }}</span>
      <q-btn
        flat
        dense
        no-caps
        icon="undo"
        :label="t('cables.undoWaypoint')"
        :disable="!rerouteWaypoints.length"
        data-testid="reroute-undo"
        @click="undoWaypoint"
      />
      <q-btn
        flat
        dense
        no-caps
        :label="t('cables.resetRoute')"
        @click="resetRoute(rerouteRow)"
      />
      <q-btn
        dense
        no-caps
        color="primary"
        icon="check"
        :label="t('cables.doneReroute')"
        data-testid="reroute-done"
        @click="rerouteKey = null"
      />
    </div>
    <div
      v-if="plotRigging.draw.value"
      class="row items-center q-gutter-xs q-mb-xs"
      data-testid="rigging-draw-bar"
    >
      <span class="text-caption text-grey-6">{{
        t(plotRigging.draw.value.kind === 'line' ? 'workspace.riggingTrussHint' : 'workspace.riggingPointHint')
      }}</span>
      <q-btn
        flat
        dense
        no-caps
        :label="t('common.cancel')"
        data-testid="rigging-draw-cancel"
        @click="plotRigging.cancel()"
      />
    </div>
    <div
      v-if="drawingAudience"
      class="row items-center q-gutter-xs q-mb-xs"
      data-testid="audience-bar"
    >
      <span class="text-caption text-grey-6">{{ t('stagePlot.audienceHint') }}</span>
      <q-btn
        dense
        no-caps
        color="primary"
        icon="check"
        :label="t('stagePlot.audienceFinish')"
        :disable="audiencePoints.length < 3"
        data-testid="audience-finish"
        @click="finishAudience"
      />
      <q-btn
        flat
        dense
        no-caps
        icon="undo"
        :label="t('cables.undoPoint')"
        :disable="!audiencePoints.length"
        @click="audiencePoints.pop()"
      />
      <q-btn
        flat
        dense
        no-caps
        :label="t('common.cancel')"
        @click="cancelAudience"
      />
    </div>
    <div
      v-if="plotFrame.show.camera.value"
      class="row items-center q-gutter-xs q-mb-xs"
      data-testid="camera-view-options"
    >
      <span class="text-caption text-grey-6">{{ t('workspace.layerCamera') }}</span>
      <q-btn-toggle
        v-model="plotFrame.cameraMode.value"
        data-view-ok
        dense
        no-caps
        unelevated
        toggle-color="primary"
        :options="[
          { label: t('stagePlot.cameraViewRange'), value: 'range' },
          { label: t('stagePlot.cameraViewChosen'), value: 'chosen' },
        ]"
      />
    </div>
    <div
      v-if="unplacedGear.length"
      class="row items-center q-gutter-xs q-mb-xs full-width"
      data-testid="unplaced-gear"
    >
      <span class="text-caption text-grey-6">{{ t('workspace.notOnPlot') }}</span>
      <q-chip
        v-for="gear in unplacedGear"
        :key="gear.id"
        dense
        clickable
        icon="add_location_alt"
        data-testid="place-gear"
        @click="placeGear(gear)"
      >
        {{ gear.name }}
      </q-chip>
    </div>
    <!-- Identify (#397): with identify on, a tap on a fixture flashes it through the job's Link. -->
    <LightingIdentifyBar
      :job-id="jobId"
      :fixtures="plotFixtures"
      on-plot
    />
    <WorkspaceCanvas
      ref="workspaceCanvas"
      class="full-width"
      :readonly="!auth.canEdit"
      :devices="canvasDevices"
      :anchors="cableAnchors"
      :edges="canvasEdges"
      :device-hints="deviceHints"
      :selected-id="graph.selectedDeviceId"
      :hint-id="graph.selectedDeviceId ? null : selection.elementId"
      :channel-info="channelInfo"
      :zoom="zoom"
      :device-scale="deviceScale"
      :hand="handTool || spaceHeld"
      :frame="plotFrame.frame.value"
      :outlets="plotFrame.outlets.value"
      :show-outlets="plotFrame.show.outlets.value"
      :show-audience="plotFrame.show.audience.value"
      :coverage-image="plotFrame.coverageImage.value"
      :coverage="plotFrame.coverage.value"
      :pressure-image="plotFrame.pressureImage.value"
      :pressure="plotFrame.pressure.value"
      :shapes="viewShapes"
      :cables="plotFrame.show.cables.value ? visibleCableRows : []"
      :power="powerLayer"
      :rigging="plotRigging.layer.value"
      :cableways="plotFrame.cablePlan.value.cableways"
      :draw-points="plotRigging.draw.value ? plotRigging.draw.value.points : drawPoints"
      :drawing="drawingWay || plotRigging.drawing.value"
      :rerouting="!!rerouteKey"
      :reroute-waypoints="rerouteWaypoints"
      :active-cable-key="rerouteKey"
      :audience-draft="audiencePoints"
      :audience-drawing="drawingAudience"
      :connect-mode="connectMode"
      :surfaces="plotSurfaces"
      @view-level="(id) => (plotFrame.level.value = id)"
      @reroute-point="addWaypoint"
      @audience-point="(p) => audiencePoints.push(p)"
      @draw-point="(p) => (plotRigging.draw.value ? plotRigging.addPoint(p) : drawPoints.push(p))"
      @move-rigging="plotRigging.moveEnd"
      @pan="(p) => (pan = p)"
      @move-outlet="moveOutlet"
      @resize="onCanvasResize"
      @select-outlet="selectOutlet"
      @select="onSelect"
      @move="move"
      @connect="connectDevices"
    />
  </div>
</template>

<script setup>
// The job page's canvas mode: the toolbar (layers, tools, zoom, 3D) and the stage plot canvas.
// Split out of JobWorkspacePage.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { computed, inject } from 'vue';
import { useQuasar } from 'quasar';
import LightingIdentifyBar from '@/components/LightingIdentifyBar.vue';
import StagePlotIcon from '@/components/StagePlotIcon.vue';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import { WORKSPACE_PAGE } from '@/components/workspace/context';
import { useLightingIdentify } from '@/composables/useLightingIdentify';
import { fixturesOf } from '@/utils/workspace';

const {
  GEAR_ELEMENTS,
  OBJECT_TYPES,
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
  cableAnchors,
  cancelAudience,
  canvasDevices,
  powerLayer,
  plotRigging,
  canvasEdges,
  channelInfo,
  connectDevices,
  connectMode,
  deviceHints,
  deviceScale,
  drawPoints,
  drawingAudience,
  drawingWay,
  finishAudience,
  fitCanvas,
  graph,
  handTool,
  jobId,
  move,
  moveOutlet,
  objectLabel,
  onCanvasResize,
  pan,
  placeGear,
  plotFrame,
  plotSurfaces,
  rerouteKey,
  rerouteRow,
  rerouteWaypoints,
  resetRoute,
  saveAudience,
  saveAudienceToVenue,
  select,
  selectOutlet,
  selection,
  spaceHeld,
  stagePlotIcon,
  stageVenueOpen,
  startAudience,
  t,
  undoWaypoint,
  unplacedGear,
  viewShapes,
  viewer3dOpen,
  visibleCableRows,
  workspaceCanvas,
  zoom,
  zoomInStep,
  zoomOutStep,
} = inject(WORKSPACE_PAGE);

const $q = useQuasar();
// On a phone the buttons after Add and Show drop their labels, so the row wraps to two lines at most
// instead of the seven it took before the "More tools" fold.
const compact = computed(() => $q.screen.lt.sm);

// Select, Hand and Connect are one choice: how a click or drag on the plot works. They were two
// independent toggles before (and both could be on). Clicking the lit option again goes back to
// Select. Viewers can pan and select but not connect.
const pointerMode = computed({
  get: () => (connectMode.value ? 'connect' : handTool.value ? 'hand' : 'select'),
  set: (mode) => {
    connectMode.value = mode === 'connect';
    handTool.value = mode === 'hand';
  },
});
const pointerModes = computed(() => [
  {
    value: 'select',
    icon: 'near_me',
    label: compact.value ? undefined : t('workspace.toolSelect'),
    attrs: { 'data-testid': 'select-tool', 'aria-label': t('workspace.toolSelect') },
  },
  {
    value: 'hand',
    icon: 'pan_tool',
    label: compact.value ? undefined : t('workspace.handTool'),
    attrs: { 'data-testid': 'hand-tool', title: t('workspace.handToolHint'), 'aria-label': t('workspace.handTool') },
  },
  {
    value: 'connect',
    icon: 'cable',
    label: compact.value ? undefined : t('workspace.toolConnect'),
    disable: !auth.canEdit,
    attrs: { 'data-testid': 'connect-tool', title: t('workspace.toolConnectHint'), 'aria-label': t('workspace.toolConnect') },
  },
]);

// The overlays in the Show menu, keyed by their plotFrame.show flag. Power loads only make sense
// with the power tree on, so they are listed (and counted) only then.
const OVERLAY_GROUPS = [
  { key: 'plot', label: 'workspace.showMenuPlot' },
  { key: 'sight', label: 'workspace.showMenuSight' },
];
const OVERLAYS = [
  { key: 'cables', group: 'plot', label: 'cables.title', testid: 'layer-cables' },
  { key: 'power', group: 'plot', label: 'workspace.layerPowerTree', testid: 'layer-power-tree' },
  { key: 'powerLoads', group: 'plot', label: 'workspace.layerPowerLoads', testid: 'layer-power-tree-loads', needs: 'power' },
  { key: 'rigging', group: 'plot', label: 'workspace.layerRigging', testid: 'layer-rigging' },
  { key: 'outlets', group: 'plot', label: 'workspace.layerOutlets', testid: 'layer-outlets' },
  { key: 'audience', group: 'plot', label: 'workspace.layerAudience', testid: 'layer-audience' },
  { key: 'coverage', group: 'sight', label: 'workspace.layerSpeakerCoverage', testid: 'layer-coverage' },
  { key: 'modes', group: 'sight', label: 'workspace.layerModes', testid: 'layer-modes' },
  { key: 'camera', group: 'sight', label: 'workspace.layerCamera', testid: 'layer-camera' },
  { key: 'projector', group: 'sight', label: 'workspace.layerProjector', testid: 'layer-projector' },
];
const overlayAvailable = (o) => !o.needs || plotFrame.show[o.needs].value;
function overlaysIn(group) {
  return OVERLAYS.filter((o) => o.group === group && overlayAvailable(o));
}
const activeOverlays = computed(() => OVERLAYS.filter((o) => overlayAvailable(o) && plotFrame.show[o.key].value));
const modeStats = computed(() =>
  plotFrame.activeMode.value && plotFrame.show.modes.value
    ? t('acoustics.modeOverlayChip', { mode: plotFrame.activeMode.value.replaceAll(',', ', ') })
    : null,
);
const coverageStats = computed(() =>
  plotFrame.show.coverage.value && plotFrame.coverage.value?.speaker_count
    ? t('acoustics.chip', {
      avg: plotFrame.coverage.value.avg_db,
      pct: plotFrame.coverage.value.covered_pct,
      target: plotFrame.minSpl.value,
    })
    : null,
);

// Tap to identify: with identify switched on in the bar above, a tap on a fixture still selects
// it and also flashes it. Viewers can't switch identify on (the toggle is data-edit), and only
// fixtures from the patch (with a fixture id) flash; any other item is just selected.
const plotFixtures = computed(() => fixturesOf(graph.devices));
const { armed: identifyArmed, identify } = useLightingIdentify(jobId);
function onSelect(id) {
  select(id);
  if (!identifyArmed.value || !auth.canEdit || !id) return;
  const fixture = plotFixtures.value.find((f) => f.id === id);
  if (fixture?.attributes?.fixture_id) identify(fixture);
}
</script>

