<template>
  <div
    class="column items-stretch"
  >
    <div
      class="row items-center q-gutter-xs q-mb-xs canvas-toolbar"
      data-testid="canvas-toolbar"
    >
      <q-btn
        dense
        no-caps
        icon="cable"
        :color="connectMode ? 'primary' : undefined"
        data-edit
        :label="t('workspace.connectTool')"
        data-testid="connect-tool"
        @click="connectMode = !connectMode"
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
      <q-btn
        dense
        no-caps
        icon="pan_tool"
        :color="handTool ? 'primary' : undefined"
        :label="t('workspace.handTool')"
        data-testid="hand-tool"
        @click="handTool = !handTool"
      >
        <q-tooltip>{{ t('workspace.handToolHint') }}</q-tooltip>
      </q-btn>
      <q-separator
        vertical
        class="q-mx-xs"
      />
      <div
        v-show="!$q.screen.lt.sm || moreTools"
        class="canvas-toolbar__more"
        data-testid="canvas-tools-more-a"
      >
        <q-btn
          dense
          no-caps
          icon="aspect_ratio"
          :label="t('workspace.gearSize')"
        >
          <q-menu>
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
          </q-menu>
        </q-btn>
        <q-btn
          dense
          no-caps
          icon="crop_free"
          :label="t('workspace.stageVenue')"
          data-testid="edit-stage-venue"
          @click="stageVenueOpen = true"
        />
        <q-btn
          dense
          no-caps
          icon="add_location_alt"
          data-edit
          :label="t('workspace.addOutletOnMap')"
          data-testid="add-outlet-map"
          @click="addOutletOnMap"
        />
        <q-btn-dropdown
          dense
          no-caps
          icon="groups"
          :label="t('stagePlot.audienceDraw')"
          data-testid="audience-menu"
        >
          <q-list>
            <q-item
              v-close-popup
              clickable
              data-testid="audience-draw"
              @click="startAudience"
            >
              <q-item-section>{{ t('stagePlot.audienceDraw') }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              data-testid="audience-edit-points"
              @click="audiencePointsOpen = true"
            >
              <q-item-section>{{ t('stagePlot.audienceEditPoints') }}</q-item-section>
            </q-item>
            <q-item
              v-if="plotFrame.frame.value.audience.length"
              v-close-popup
              clickable
              data-testid="audience-clear"
              @click="saveAudience([])"
            >
              <q-item-section>{{ t('stagePlot.audienceClear') }}</q-item-section>
            </q-item>
            <q-item
              v-if="plotFrame.frame.value.audience.length && plotFrame.job.value?.venue_id"
              v-close-popup
              clickable
              data-testid="audience-save-venue"
              @click="saveAudienceToVenue"
            >
              <q-item-section>{{ t('stagePlot.audienceSaveVenue') }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <!-- trusses and hang points (#383), drawn like a cableway: a truss takes two clicks (its
             ends), a hang point one -->
        <q-btn-dropdown
          dense
          no-caps
          icon="linear_scale"
          data-edit
          :label="t('workspace.riggingTool')"
          data-testid="rigging-menu"
        >
          <q-list>
            <q-item
              v-close-popup
              clickable
              data-testid="rig-draw-truss"
              @click="plotRigging.start(null, 'line')"
            >
              <q-item-section>{{ t('workspace.riggingDrawTruss') }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              data-testid="rig-place-point"
              @click="plotRigging.start(null, 'point')"
            >
              <q-item-section>{{ t('workspace.riggingPlacePoint') }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
      </div>
      <q-btn-dropdown
        dense
        no-caps
        icon="speaker"
        data-edit
        :label="t('workspace.addGearElement')"
        data-testid="add-gear-element"
      >
        <q-list>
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
              v-close-popup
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
      </q-btn-dropdown>
      <q-btn-dropdown
        dense
        no-caps
        icon="category"
        data-edit
        :label="t('workspace.addObject')"
        data-testid="add-object"
      >
        <!-- Built-in presets grouped by category, then the original basic shapes. The
             list scrolls so all categories stay reachable on a tablet or phone. -->
        <q-list style="max-height: 60vh">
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
              v-close-popup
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
            v-close-popup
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
      </q-btn-dropdown>
      <!-- On a phone the ~20 plot tools wrapped into seven rows and left the plot a third of the
           screen. There the main tools (connect, zoom, fit, hand, add gear, add object) stay and
           the rest (sizes, audience, layers, views) open with this toggle. The hidden groups are
           `display: contents`, so on wider screens the toolbar is laid out exactly as before. -->
      <q-btn
        v-if="$q.screen.lt.sm"
        dense
        no-caps
        icon="tune"
        :color="moreTools ? 'primary' : undefined"
        :label="t('workspace.moreTools')"
        :aria-expanded="moreTools ? 'true' : 'false'"
        data-testid="more-tools"
        @click="moreTools = !moreTools"
      />
      <div
        v-show="!$q.screen.lt.sm || moreTools"
        class="canvas-toolbar__more"
        data-testid="canvas-tools-more-b"
      >
        <q-btn
          dense
          no-caps
          icon="cable"
          :color="plotFrame.show.cables.value ? 'primary' : undefined"
          :label="t('cables.title')"
          data-testid="layer-cables"
          @click="plotFrame.show.cables.value = !plotFrame.show.cables.value"
        />
        <!-- the power tree over the plot (#382): status per node, feeds, the outlet link; the load
             lines have a toggle of their own, there can be many -->
        <q-btn
          dense
          no-caps
          icon="bolt"
          :color="plotFrame.show.power.value ? 'primary' : undefined"
          :label="t('workspace.layerPowerTree')"
          data-testid="layer-power-tree"
          @click="plotFrame.show.power.value = !plotFrame.show.power.value"
        />
        <q-btn
          v-if="plotFrame.show.power.value"
          dense
          no-caps
          icon="electrical_services"
          :color="plotFrame.show.powerLoads.value ? 'primary' : undefined"
          :label="t('workspace.layerPowerLoads')"
          data-testid="layer-power-tree-loads"
          @click="plotFrame.show.powerLoads.value = !plotFrame.show.powerLoads.value"
        />
        <q-btn
          dense
          no-caps
          icon="linear_scale"
          :color="plotFrame.show.rigging.value ? 'primary' : undefined"
          :label="t('workspace.layerRigging')"
          data-testid="layer-rigging"
          @click="plotFrame.show.rigging.value = !plotFrame.show.rigging.value"
        />
        <q-btn
          dense
          no-caps
          :color="plotFrame.show.outlets.value ? 'primary' : undefined"
          data-testid="layer-outlets"
          @click="plotFrame.show.outlets.value = !plotFrame.show.outlets.value"
        >
          <StagePlotIcon
            :path="OUTLET_ICON"
            :size="18"
            class="q-mr-xs"
          />
          {{ t('workspace.layerOutlets') }}
        </q-btn>
        <q-btn
          dense
          no-caps
          icon="groups"
          :color="plotFrame.show.audience.value ? 'primary' : undefined"
          :label="t('workspace.layerAudience')"
          data-testid="layer-audience"
          @click="plotFrame.show.audience.value = !plotFrame.show.audience.value"
        />
        <q-btn
          dense
          no-caps
          icon="surround_sound"
          :color="plotFrame.show.coverage.value ? 'primary' : undefined"
          :label="t('workspace.layerSpeakerCoverage')"
          data-testid="layer-coverage"
          @click="plotFrame.show.coverage.value = !plotFrame.show.coverage.value"
        />
        <q-btn
          dense
          no-caps
          icon="graphic_eq"
          :color="plotFrame.show.modes.value ? 'primary' : undefined"
          :label="t('workspace.layerModes')"
          data-testid="layer-modes"
          @click="plotFrame.show.modes.value = !plotFrame.show.modes.value"
        />
        <q-chip
          v-if="plotFrame.activeMode.value && plotFrame.show.modes.value"
          dense
          square
          data-testid="mode-stats"
        >
          {{ t('acoustics.modeOverlayChip', { mode: plotFrame.activeMode.value.replaceAll(',', ', ') }) }}
        </q-chip>
        <q-chip
          v-if="plotFrame.show.coverage.value && plotFrame.coverage.value?.speaker_count"
          dense
          square
          data-testid="coverage-stats"
        >
          {{ t('acoustics.chip', {
            avg: plotFrame.coverage.value.avg_db,
            pct: plotFrame.coverage.value.covered_pct,
            target: plotFrame.minSpl.value,
          }) }}
        </q-chip>
        <q-btn
          dense
          no-caps
          icon="tune"
          :label="t('acoustics.open')"
          data-testid="open-acoustics"
          @click="acousticsOpen = true"
        />
        <q-btn
          dense
          no-caps
          icon="view_in_ar"
          :label="t('placement.view3d')"
          data-testid="open-3d"
          @click="viewer3dOpen = true"
        />
        <q-btn
          dense
          no-caps
          icon="videocam"
          :color="plotFrame.show.camera.value ? 'primary' : undefined"
          :label="t('workspace.layerCamera')"
          data-testid="layer-camera"
          @click="plotFrame.show.camera.value = !plotFrame.show.camera.value"
        />
        <q-btn
          dense
          no-caps
          icon="cast"
          :color="plotFrame.show.projector.value ? 'primary' : undefined"
          :label="t('workspace.layerProjector')"
          data-testid="layer-projector"
          @click="plotFrame.show.projector.value = !plotFrame.show.projector.value"
        />
      </div>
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
import LightingIdentifyBar from '@/components/LightingIdentifyBar.vue';
import StagePlotIcon from '@/components/StagePlotIcon.vue';
import WorkspaceCanvas from '@/components/WorkspaceCanvas.vue';
import { WORKSPACE_PAGE } from '@/components/workspace/context';
import { useLightingIdentify } from '@/composables/useLightingIdentify';
import { fixturesOf } from '@/utils/workspace';

const {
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
  moreTools,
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

<style scoped>
/* moved from JobWorkspacePage.vue with this markup */
/* the plot tools folded away on phones; elsewhere they are plain toolbar items */
.canvas-toolbar__more {
  display: contents;
}
</style>
