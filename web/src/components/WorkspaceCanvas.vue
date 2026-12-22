<template>
  <div
    ref="host"
    class="canvas-host"
    :class="{ 'hand-cursor': panning, 'viewport-mode': viewport }"
    :data-zoom="curZoom"
    :data-pan="`${Math.round(pan.x)},${Math.round(pan.y)}`"
    :data-offset="`${Math.round(offset.x)},${Math.round(offset.y)}`"
    :data-cables="cableLines.length"
    :data-links="lines.length"
    :data-canvas-devices="devices.length"
    :data-selected="selectedId || ''"
    :data-hint="hintId || ''"
    :data-channel-badges="channelMarks.map((m) => m.text.text).join('|')"
    :data-channel-lines="channelMarks.reduce((n, m) => n + m.lines, 0)"
    :data-outlets="outlets.length"
    :data-has-coverage="coverageImage ? 'true' : 'false'"
    :data-has-modes="pressureImage ? 'true' : 'false'"
    :data-preset-icons="orderedDevices.filter((d) => itemOf(d)).length"
    :data-stack-ids="orderedDevices.map((d) => d.id).join(',')"
    :data-level="viewLevel || 'all'"
    :data-ghosted="orderedDevices.filter((d) => ghosted(d)).length"
    :data-power-nodes="powerShapes ? powerShapes.badges.map((b) => `${b.name}:${b.status}`).join('|') : ''"
    :data-power-runs="powerShapes ? powerShapes.runs.length : 0"
    :data-power-loads="powerShapes ? powerShapes.loads.length : 0"
    :data-power-outlet-links="powerShapes ? powerShapes.outletLinks.length : 0"
    :data-power-labels="powerShapes ? powerShapes.runs.filter((r) => r.label).map((r) => r.label.text).join('|') : ''"
    :data-rigging="riggingShapes ? riggingShapes.shapes.map((r) => `${r.name}:${r.status}`).join('|') : ''"
    :data-rigging-ties="riggingShapes ? riggingShapes.ties.length : 0"
    :data-rigging-handles="riggingShapes ? riggingShapes.handles.map((h) => `${Math.round(h.config.x)},${Math.round(h.config.y)}`).join('|') : ''"
    :data-rigging-loads="riggingShapes ? riggingShapes.shapes.filter((r) => r.loadLabel).map((r) => r.loadLabel.text).join('|') : ''"
    data-testid="workspace-canvas"
    @pointerdown="blurFieldOnCanvasPress"
    @wheel="onWheel"
    @touchstart="onHostTouchStart"
    @touchmove="onHostTouchMove"
    @touchend="onHostTouchEnd"
    @touchcancel="onHostTouchEnd"
  >
    <!-- dragDistance: in viewport mode the whole stage is draggable, so a few px of finger jitter
         must still count as a tap that selects gear, not as a pan. -->
    <v-stage
      ref="stageRef"
      :config="{ width: size.width, height: size.height, x: offset.x, y: offset.y, draggable: panning || backgroundPan, dragDistance: viewport ? 4 : 0 }"
      @click="onStageClick"
      @tap="onStageClick"
      @dragend="onStagePanEnd"
      @mousemove="onMove"
      @touchmove="onMove"
      @mouseleave="onLeave"
      @mouseup="endLink"
      @touchend="onTouchEnd"
    >
      <v-layer>
        <v-rect :config="{ x: -offset.x, y: -offset.y, width: size.width, height: size.height, fill: bg, listening: false }" />
        <template v-if="frame">
          <v-rect :config="venueConfig" />
          <v-line
            v-if="footprintLine"
            :config="footprintLine"
          />
          <!-- a drawn stage outline replaces the rectangle; painting both showed two stages -->
          <v-rect
            v-if="!stageLine"
            :config="stageConfig"
          />
          <v-rect
            v-for="(tread, i) in treadRects"
            :key="`tread-${i}`"
            :config="tread"
          />
          <v-text
            v-for="label in treadLabels"
            :key="`stair-label-${label.id}`"
            :config="label"
          />
          <v-line
            v-if="stageLine"
            :config="stageLine"
          />
          <v-image
            v-if="coverageImage"
            :config="coverageConfig"
          />
          <!-- One room-mode pressure pattern over the same venue frame: blue nodal planes are
               where that frequency is missing, red antinodes where it is reinforced. -->
          <v-image
            v-if="pressureImage"
            :config="pressureConfig"
          />
          <v-line
            v-for="shape in shapeLines"
            :key="shape.id"
            :config="shape.config"
          />
          <v-line
            v-if="audienceLine"
            :config="audienceLine"
          />
          <!-- Level view (#269): the chosen level's floor outlined, and where it lies under a
               solid floor (the ground under an installed deck) shaded: nothing stands there. -->
          <v-line
            v-for="cfg in levelShapes"
            :key="cfg.key"
            :config="cfg"
          />
          <v-line
            v-for="way in wayLines"
            :key="way.id"
            :config="way.config"
          />
          <v-line
            v-for="cable in cableLines"
            :key="cable.id"
            :config="cable.config"
          />
          <v-line
            v-if="draftLine"
            :config="draftLine"
          />
          <v-circle
            v-for="(wp, i) in rerouteWaypoints"
            :key="'wp' + i"
            :config="{ x: (wp[0] + origin.x) * curZoom, y: (wp[1] + origin.y) * curZoom, radius: 5, fill: '#ffb300', listening: false }"
          />
          <v-line
            v-if="audienceDraftLine"
            :config="audienceDraftLine"
          />
          <v-group
            v-for="outlet in outletMarks"
            :key="outlet.id"
            :config="{ id: `outlet:${outlet.id}`, x: outlet.x, y: outlet.y, draggable: !props.readonly && !connectMode && !panning }"
            @dragend="(e) => onOutletDrop(outlet, e)"
            @click="emit('select-outlet', outlet.id)"
            @tap="emit('select-outlet', outlet.id)"
          >
            <v-circle :config="{ radius: connectMode ? 11 : 7, fill: '#FFEB3B', stroke: '#F9A825', strokeWidth: 2 }" />
            <!-- the shared outlet icon (the same one as the outlet preset and the power lists) -->
            <v-path :config="outletIconConfig(connectMode ? 11 : 7)" />
            <v-text :config="{ text: outlet.label, fontSize: 10, x: 14, y: -5, fill: '#ddd', listening: false }" />
          </v-group>
        </template>
        <!-- straight centre-to-centre signal lines; the crew view turns them off (showLinks) and
             shows only the routed cables, which follow cableways and avoid the audience -->
        <v-line
          v-for="line in lines"
          :key="line.id"
          :config="{ points: line.points, stroke: line.color, strokeWidth: 2, opacity: 0.8 }"
        />
        <!-- the power layer (#382): loads to their node (thin), the venue outlet to the node it
             supplies (dashed), feeds between nodes in the fed node's status colour; a feed's
             connector and phase show while it is hovered or tapped, or an end is selected -->
        <template v-if="powerShapes">
          <v-line
            v-for="load in powerShapes.loads"
            :key="`pl-${load.id}`"
            :config="load.line"
          />
          <v-line
            v-for="tie in powerShapes.outletLinks"
            :key="`po-${tie.id}`"
            :config="tie.line"
          />
          <v-line
            v-for="run in powerShapes.runs"
            :key="`pr-${run.id}`"
            :config="run.line"
            @mouseenter="powerHover = run.id"
            @mouseleave="powerHover = null"
            @click="powerHover = run.id"
            @tap="powerHover = run.id"
          />
        </template>
        <!-- the rigging layer (#383): each truss as a thick line, each hang point as a ring, in its
             capacity colour (under / near / over, utils/plotRigging.js), and a thin tie from every
             hung load on the plot to where it meets its truss. Drawn under the gear, which hangs
             from it; a click selects the rigging point like any item. -->
        <template v-if="riggingShapes">
          <v-line
            v-for="tie in riggingShapes.ties"
            :key="`rt-${tie.id}`"
            :config="tie.line"
          />
          <template
            v-for="shape in riggingShapes.shapes"
            :key="`rs-${shape.id}`"
          >
            <v-line
              v-if="shape.kind === 'line'"
              :config="shape.line"
              @mouseenter="riggingHover = shape.id"
              @mouseleave="riggingHover = null"
              @click="onRiggingClick(shape.id)"
              @tap="onRiggingClick(shape.id)"
            />
            <v-circle
              v-else
              :config="shape.marker"
              @mouseenter="riggingHover = shape.id"
              @mouseleave="riggingHover = null"
              @click="onRiggingClick(shape.id)"
              @tap="onRiggingClick(shape.id)"
              @dragend="(e) => onRiggingEndDrop(shape.id, 0, e)"
            />
          </template>
        </template>
        <v-line
          v-if="link.from"
          :config="{
            points: link.points,
            stroke: '#FFFFFF',
            strokeWidth: 2,
            dash: [6, 4],
            listening: false,
          }"
        />
        <v-group
          v-for="device in orderedDevices"
          :key="device.id"
          :config="{
            id: device.id,
            x: (device.canvas_x_cm + origin.x) * curZoom,
            y: (device.canvas_y_cm + origin.y) * curZoom,
            rotation: device.canvas_rotation || 0,
            // an item on another level than the one viewed is ghosted: seen, tappable (to open it
            // in the inspector), not draggable
            opacity: ghosted(device) ? 0.25 : 1,
            draggable: !props.readonly && !connectMode && !panning && !measureMode && !ghosted(device),
          }"
          @click="onDeviceClick(device)"
          @tap="onDeviceClick(device)"
          @dragend="(e) => onDrop(device, e)"
          @mousedown="startLink(device)"
          @touchstart="startLink(device)"
        >
          <v-rect
            :config="{
              width: box(device).w,
              height: box(device).h,
              cornerRadius: 4,
              dash: isPlotElement(device) ? [6, 3] : undefined,
              fill: fillFor(device),
              stroke: device.id === selectedId ? '#FFFFFF' : device.id === hintId ? '#26A69A' : powerStroke(device) || strokeFor(device),
              strokeWidth: device.id === selectedId || device.id === hintId || powerStroke(device) ? 3 : 1,
            }"
          />
          <v-line
            v-if="frontConfig(device, itemOf(device))"
            :config="frontConfig(device, itemOf(device))"
          />
          <!-- The icon and the label are turned back about the box centre by the item's own turn
               (uprightTurn), so whatever the angle they still read the right way up. -->
          <v-group :config="uprightConfig(device)">
            <v-path
              v-if="itemOf(device)"
              :config="iconConfig(device, itemOf(device))"
            />
            <v-text
              :config="{
                x: 4,
                y: itemOf(device)?.explicit ? visibleBox(device).h * 0.73 : 3,
                width: Math.max(8, visibleBox(device).w - 8),
                height: itemOf(device)?.explicit
                  ? Math.max(8, visibleBox(device).h * 0.25)
                  : Math.max(8, visibleBox(device).h - 6),
                text: visibleBox(device).w >= 40 ? device.name : '',
                fontSize: itemOf(device)?.explicit
                  ? Math.min(10, Math.max(7, Math.round(visibleBox(device).h * 0.16)))
                  : Math.min(12, Math.max(8, Math.round(visibleBox(device).h * 0.4))),
                align: itemOf(device)?.explicit ? 'center' : 'left',
                fill: '#FFFFFF',
                ellipsis: true,
                wrap: 'none',
              }"
            />
          </v-group>
        </v-group>
        <!-- each power node's load against its rating, in its status colour (power layer, #382) -->
        <template v-if="powerShapes">
          <v-label
            v-for="badge in powerShapes.badges"
            :key="`pb-${badge.id}`"
            :config="{ x: badge.x, y: badge.y, listening: false }"
          >
            <v-tag :config="{ fill: badge.color, cornerRadius: 3 }" />
            <v-text :config="{ text: badge.text, fontSize: 10, padding: 2, fill: '#FFFFFF' }" />
          </v-label>
          <v-label
            v-for="run in powerShapes.runs.filter((r) => r.label)"
            :key="`prl-${run.id}`"
            :config="{ x: run.label.x, y: run.label.y, listening: false }"
          >
            <v-tag :config="{ fill: '#263238', cornerRadius: 3, opacity: 0.9 }" />
            <v-text :config="{ text: run.label.text, fontSize: 10, padding: 3, fill: '#FFFFFF' }" />
          </v-label>
        </template>
        <!-- a truss's name and trim height by its first end, its load against its capacity while it
             is hovered or selected, and the ends of the selected one as handles to drag -->
        <template v-if="riggingShapes">
          <template
            v-for="shape in riggingShapes.shapes"
            :key="`rl-${shape.id}`"
          >
            <v-label :config="{ x: shape.nameLabel.x, y: shape.nameLabel.y, listening: false }">
              <v-tag :config="{ fill: '#263238', cornerRadius: 3, opacity: 0.85 }" />
              <v-text :config="{ text: shape.nameLabel.text, fontSize: 10, padding: 2, fill: '#FFFFFF' }" />
            </v-label>
            <v-label
              v-if="shape.loadLabel"
              :config="{ x: shape.loadLabel.x, y: shape.loadLabel.y, listening: false }"
            >
              <v-tag :config="{ fill: shape.color, cornerRadius: 3 }" />
              <v-text :config="{ text: shape.loadLabel.text, fontSize: 10, padding: 3, fill: '#FFFFFF' }" />
            </v-label>
          </template>
          <v-circle
            v-for="handle in riggingShapes.handles"
            :key="`rh-${handle.id}-${handle.index}`"
            :config="handle.config"
            @dragend="(e) => onRiggingEndDrop(handle.id, handle.index, e)"
          />
        </template>
        <!-- Each plot item's channels (issue #325): a badge above it ("1–5 Kick") and, when on, the
             list under it. Drawn upright against the item's footprint, never turned with it. -->
        <template
          v-for="mark in channelMarks"
          :key="`chan-${mark.id}`"
        >
          <v-label :config="mark.badge">
            <v-tag :config="mark.tag" />
            <v-text :config="mark.text" />
          </v-label>
          <v-label
            v-if="mark.list"
            :config="mark.list"
          >
            <v-tag :config="mark.tag" />
            <v-text :config="mark.listText" />
          </v-label>
        </template>
        <template v-if="frame">
          <!-- distances from the selected item to the stage edges and its neighbours -->
          <template
            v-for="(gap, i) in gapMarks"
            :key="`gap-${i}`"
          >
            <v-line :config="gap.line" />
            <v-text :config="gap.label" />
          </template>
          <!-- the measure tool: the shortest line between the two things picked -->
          <template v-if="measureShape">
            <v-line :config="measureShape.line" />
            <v-circle
              v-for="(dot, i) in measureShape.dots"
              :key="`dot-${i}`"
              :config="dot"
            />
            <v-text
              v-if="measureShape.label"
              :config="measureShape.label"
            />
          </template>
          <!-- rulers along the top and left edge; 0 is the venue corner, green marks the stage -->
          <template v-if="showRulers">
            <v-rect :config="rulerBands.top" />
            <v-rect :config="rulerBands.left" />
            <v-line
              v-for="tick in rulerTicks.lines"
              :key="tick.id"
              :config="tick.config"
            />
            <v-text
              v-for="tick in rulerTicks.labels"
              :key="tick.id"
              :config="tick.config"
            />
          </template>
        </template>
      </v-layer>
    </v-stage>
    <!-- Hovering the level map reads the level at that point; the badge follows the pointer. -->
    <div
      v-if="probe"
      class="coverage-probe"
      :style="{ left: `${probe.left}px`, top: `${probe.top}px` }"
      data-testid="coverage-probe"
    >
      <div v-if="probe.db !== undefined">
        {{ t('acoustics.probe', {
          db: probe.db ?? '–',
          x: (probe.level_cm.x / 100).toFixed(1),
          y: (probe.level_cm.y / 100).toFixed(1),
        }) }}
      </div>
      <div v-if="probe.pressure !== undefined">
        {{ t('acoustics.probePressure', {
          pct: Math.round((probe.pressure ?? 0) * 100),
          x: (probe.mode_cm.x / 100).toFixed(1),
          y: (probe.mode_cm.y / 100).toFixed(1),
        }) }}
      </div>
    </div>
    <div
      class="canvas-tools"
      data-testid="canvas-tools"
    >
      <q-btn-dropdown
        v-if="levels.length > 1"
        dense
        rounded
        no-caps
        size="sm"
        icon="layers"
        :color="viewLevel ? 'primary' : 'grey-8'"
        :label="viewLevel ? levelName(viewLevel) : t('workspace.levelAll')"
        data-testid="tool-level"
      >
        <q-list dense>
          <q-item
            v-close-popup
            clickable
            :active="!viewLevel"
            data-testid="tool-level-all"
            @click="setViewLevel(null)"
          >
            <q-item-section>{{ t('workspace.levelAll') }}</q-item-section>
          </q-item>
          <q-item
            v-for="l in levels"
            :key="l.id"
            v-close-popup
            clickable
            :active="viewLevel === l.id"
            :data-testid="`tool-level-${l.id}`"
            @click="setViewLevel(l.id)"
          >
            <q-item-section>{{ l.name }}</q-item-section>
            <q-item-section side>
              {{ (l.z / 100).toFixed(1) }} m
            </q-item-section>
          </q-item>
        </q-list>
      </q-btn-dropdown>
      <q-btn
        v-if="viewport"
        dense
        round
        size="sm"
        icon="fit_screen"
        :color="autoFit ? 'primary' : 'grey-8'"
        :aria-label="t('workspace.toolFit')"
        data-testid="tool-fit"
        @click="fitToContent"
      >
        <q-tooltip>{{ t('workspace.toolFit') }}</q-tooltip>
      </q-btn>
      <q-btn
        dense
        round
        size="sm"
        icon="straighten"
        :color="showRulers ? 'primary' : 'grey-8'"
        :aria-label="t('workspace.toolRulers')"
        data-testid="tool-rulers"
        @click="showRulers = !showRulers"
      >
        <q-tooltip>{{ t('workspace.toolRulers') }}</q-tooltip>
      </q-btn>
      <q-btn
        dense
        round
        size="sm"
        icon="square_foot"
        :color="measureMode ? 'primary' : 'grey-8'"
        :aria-label="t('workspace.toolMeasure')"
        data-testid="tool-measure"
        @click="toggleMeasure"
      >
        <q-tooltip>{{ t('workspace.toolMeasureHint') }}</q-tooltip>
      </q-btn>
      <q-btn
        dense
        round
        size="sm"
        icon="social_distance"
        :color="showDistances ? 'primary' : 'grey-8'"
        :aria-label="t('workspace.toolDistances')"
        data-testid="tool-distances"
        @click="showDistances = !showDistances"
      >
        <q-tooltip>{{ t('workspace.toolDistancesHint') }}</q-tooltip>
      </q-btn>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { FIT_MARGIN_PX, FREE_SPACE_CM, stairTreads } from '@/utils/plotFrame';
import { centroid, contains, heightOn, itemLevel, levelAfterMove, levelChoices } from '@/utils/surfaces';
import { clampOffset, contentBoundsCm, fitView, padFromBounds, zoomAround } from '@/utils/plotBounds';
import { levelAt, pressureAt } from '@/utils/acoustics';
import { gearPresetForDevice, objectColor } from '@/utils/plotObjects';
import { resolveStagePlotItem } from '@/utils/stagePlotPresets';
import { POWER_STATUS_COLOR } from '@/utils/plotPower';
import { RIGGING_STATUS_COLOR, nearestOnSegment } from '@/utils/plotRigging';
import { stagePlotIcon } from '@/utils/stagePlotIcons';
import {
  defaultBoxCm,
  SIGNAL_COLOR,
  boxFor,
  isSidewaysTurn,
  uprightTurn,
  centerOf,
  venueSpotOf,
  isPlotElement,
  needsBookingRequest,
} from '@/utils/workspace';
import {
  deviceRectCm,
  formatLength,
  neighbourGaps,
  rectPolygon,
  shortestLink,
  tickStep,
} from '@/utils/plotMeasure';

// ``frame`` (see utils/plotFrame.js) is the venue/stage the gear sits in. Without it the canvas is
// a plain board. Gear coordinates are stage-relative, so everything is drawn at (origin + x) and
// the drop handler subtracts the origin again.
const props = defineProps({
  frame: { type: Object, default: null },
  outlets: { type: Array, default: () => [] },
  showOutlets: { type: Boolean, default: true },
  showAudience: { type: Boolean, default: true },
  coverageImage: { type: Object, default: null },
  // the level grid the image was built from, so the pointer can read a point's dB SPL
  coverage: { type: Object, default: null },
  pressureImage: { type: Object, default: null },
  pressure: { type: Object, default: null },
  shapes: { type: Array, default: () => [] },
  // routed cables ({ key, points, mode }), cableways ({ id, points }) and the cableway being drawn
  cables: { type: Array, default: () => [] },
  cableways: { type: Array, default: () => [] },
  drawPoints: { type: Array, default: () => [] },
  drawing: { type: Boolean, default: false },
  // the cable being rerouted by hand: a click adds a waypoint (stage cm) it must pass through
  rerouting: { type: Boolean, default: false },
  rerouteWaypoints: { type: Array, default: () => [] },
  activeCableKey: { type: String, default: null },
  // the audience area being outlined (venue cm) and whether a click adds a corner of it
  audienceDraft: { type: Array, default: () => [] },
  audienceDrawing: { type: Boolean, default: false },
  devices: { type: Array, default: () => [] },
  // element node id -> "kind name" of its linked device, used to auto-guess an icon for legacy items
  deviceHints: { type: Object, default: () => ({}) },
  edges: { type: Array, default: () => [] },
  // Positions for cable ends that are not drawn as devices (a device shown as a plot element).
  anchors: { type: Array, default: () => [] },
  selectedId: { type: String, default: null },
  // an item to point out without selecting it (issue #324: picked from the channel list on a phone,
  // where opening the inspector sheet would cover it); drawn with a secondary-colour outline
  hintId: { type: String, default: null },
  // element node id -> { badge, lines } (utils/channelBadge.elementChannelInfo): what each plot
  // item shows of its channels (issue #325); null draws none
  channelInfo: { type: Map, default: null },
  zoom: { type: Number, default: 0.8 },
  deviceScale: { type: Number, default: 1 },
  // the hand tool (or Space) pans a map that is zoomed in beyond the standard fit
  hand: { type: Boolean, default: false },
  connectMode: { type: Boolean, default: false },
  // read-only views (e.g. the crew share link) keep the same look and the tap-to-select
  // interaction, but disable dragging gear, panning by hand, and cable linking.
  readonly: { type: Boolean, default: false },
  // Editors (the base rig) keep empty room around everything, so a cableway or an item can be put
  // outside the venue, and let the background be dragged to pan there.
  freeSpace: { type: Boolean, default: false },
  // A self-contained map window (the crew view): fitted to everything drawn, panned by mouse or
  // finger drag, zoomed by wheel, trackpad pinch or two-finger pinch, with a fit button. The `zoom`
  // prop is then only the starting value; the canvas owns its zoom.
  viewport: { type: Boolean, default: false },
  // Draw the straight signal lines between connected gear (`edges`). Routed cables are separate.
  showLinks: { type: Boolean, default: true },
  // The venue's roofs and floors (the job's or venue's `effective_surfaces`, venue cm; #269). With
  // more than one level the tools get a level picker: the picked level's items stay as they are,
  // the rest are ghosted. A drop that leaves an item off its explicit level puts it back on auto.
  surfaces: { type: Array, default: () => [] },
  // The power layer (#382), utils/plotPower.js `powerOverlay`: { nodes, runs, loads, outletLinks },
  // or null when the layer is off.
  power: { type: Object, default: null },
  // The rigging layer (#383), utils/plotRigging.js `riggingOverlay`: { shapes, ties, hung }, or
  // null when the layer is off.
  rigging: { type: Object, default: null },
});
const emit = defineEmits(['select', 'move', 'connect', 'pan', 'resize', 'move-outlet', 'select-outlet', 'draw-point', 'audience-point', 'reroute-point', 'view-level', 'move-rigging']);

const $q = useQuasar();
const { t } = useI18n({ useScope: 'global' });
const host = ref(null);
const stageRef = ref(null);
const link = reactive({ from: null, points: [0, 0, 0, 0] });
// The level-map readout follows the pointer while the coverage layer is on.
const probe = ref(null);
const hostWidth = ref(800);
// The map is drawn at full size and the page scrolls, so there are no scrollbars on the map. Only
// when it is zoomed in beyond the standard fit (the venue as wide as the page) does the map get a
// viewport of its own and move by panning with the hand tool.
// With `viewport` (the crew view) the canvas instead owns its view: a fixed-size window that is
// fitted to everything drawn, panned by mouse or finger drag and zoomed by wheel, trackpad or pinch.
// The rectangle (stage-relative cm) a device covers. Declared before `pad` and the watchers below
// on purpose: they evaluate it during setup, and a `const` used before its line is a ReferenceError
// (it broke every canvas that mounted with gear already loaded, e.g. the crew view).
const rectOf = (device) =>
  isPlotElement(device)
    ? deviceRectCm(device, 1, { w: 60, h: 60 })
    : deviceRectCm(device, props.deviceScale, defaultBoxCm(device));

// In viewport mode the zoom is the canvas's own (fit, wheel, pinch); otherwise the page's prop.
// Every px conversion below reads `curZoom.value`, never `props.zoom`, so both modes draw alike.
const viewZoom = ref(props.zoom);
const curZoom = computed(() => (props.viewport ? viewZoom.value : props.zoom));

// Things can sit outside the venue (a tech closet at (-50, 60), gear beyond the far wall). The
// board grows to enclose them: `pad` is the extra room (cm) on each side. The Konva stage is
// shifted by the left/top pad, so every shape keeps its plain venue coordinates (a negative x just
// lands left of the venue) and nothing else has to know about the extra room. 40 cm of margin is
// kept past the outermost thing so it is not flush against the edge of the canvas. What counts as
// "drawn" (gear, polygons, stairs, audience, outlets, cableways, routed cables) is decided in one
// place, utils/plotBounds.js, shared with the viewport's fit.
const OUTSIDE_MARGIN_CM = 40;
// With `freeSpace`, this much empty board is always kept beyond the outermost thing on every side
const bounds = computed(() =>
  contentBoundsCm({
    frame: props.frame,
    devices: props.devices,
    rectOf,
    outlets: props.showOutlets ? props.outlets : [],
    cableways: props.cableways,
    cables: props.cables,
    drawPoints: props.drawPoints,
  }),
);
// A fixed pixel margin of air around the venue (FIT_MARGIN_PX, as cm at the current zoom) on top of
// the room for things outside it, so the walls are not flush against the canvas edge and stay clear
// of the rulers and inspector. The free-space editors already keep a wide empty border.
const edgeMarginCm = computed(() =>
  props.frame && !props.viewport && !props.freeSpace ? Math.ceil(FIT_MARGIN_PX / curZoom.value) : 0,
);
const pad = computed(() => {
  const p = padFromBounds(bounds.value, props.frame, OUTSIDE_MARGIN_CM, props.freeSpace ? FREE_SPACE_CM : 0);
  const m = edgeMarginCm.value;
  return { l: p.l + m, t: p.t + m, r: p.r + m, b: p.b + m };
});
const mapSize = computed(() => ({
  width: props.frame ? (props.frame.width + pad.value.l + pad.value.r) * curZoom.value : hostWidth.value,
  height: props.frame ? (props.frame.height + pad.value.t + pad.value.b) * curZoom.value : 0,
}));
// Zoomed in = the venue itself is wider than the host. Room added only for things outside the
// venue (see `pad`) does not count: that makes the board scroll instead of clipping it.
const zoomedIn = computed(
  () =>
    Boolean(props.frame) &&
    (props.freeSpace
      ? mapSize.value.width
      : props.frame.width * curZoom.value + 2 * FIT_MARGIN_PX) > hostWidth.value + 1,
);
// Konva draws on a <canvas>, which does not take focus, so a press on it leaves a text field
// elsewhere focused. Space then types into that field instead of holding the hand, so drop the
// focus when the canvas is pressed.
function blurFieldOnCanvasPress() {
  const el = document.activeElement;
  if (el && el !== document.body && ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) el.blur();
}
const panning = computed(() => props.viewport || ((props.hand || props.readonly) && zoomedIn.value));
// In an editor the background can always be dragged to pan; gear stays draggable because it is a
// draggable node of its own (unlike `panning`, which turns gear dragging off for the hand tool).
const backgroundPan = computed(() => props.freeSpace && zoomedIn.value);
const viewportHeight = computed(() => Math.max(300, Math.round(window.innerHeight * 0.7)));
// The viewport-mode window: as wide as the host, and as tall as the plot needs at a width fit,
// between a usable minimum and 70% of the screen (so the page around it can still be scrolled).
const VIEW_MARGIN_PX = 16;
const viewSize = computed(() => {
  const minHeight = $q.screen.lt.sm ? 320 : 420;
  const b = bounds.value;
  if (!b) return { width: hostWidth.value, height: minHeight };
  const widthFit = (hostWidth.value - 2 * VIEW_MARGIN_PX) / Math.max(1, b.maxX - b.minX);
  const wanted = Math.ceil((b.maxY - b.minY) * widthFit + 2 * VIEW_MARGIN_PX);
  return { width: hostWidth.value, height: Math.max(minHeight, Math.min(wanted, viewportHeight.value)) };
});
const size = computed(() => {
  if (props.viewport) return viewSize.value;
  const minHeight = $q.screen.lt.sm ? 380 : 520;
  if (!props.frame) return { width: hostWidth.value, height: minHeight };
  if (zoomedIn.value) {
    return { width: hostWidth.value, height: Math.min(mapSize.value.height, viewportHeight.value) };
  }
  return { width: Math.max(hostWidth.value, mapSize.value.width), height: Math.max(minHeight, mapSize.value.height) };
});

// Pan offset of the map inside its viewport, kept so the map always covers the viewport. In
// viewport mode `pan` is instead the screen position (px) of the venue's (0, 0), i.e. the whole
// stage offset: the pad is not added, so a pad that changes (gear moved past the wall live) never
// makes the crew's view jump.
const pan = reactive({ x: 0, y: 0 });
// Where the Konva stage puts the venue's (0, 0) on screen. Shapes, rulers and the background all
// derive from this one value.
const offset = computed(() =>
  props.viewport
    ? { x: pan.x, y: pan.y }
    : { x: pan.x + pad.value.l * curZoom.value, y: pan.y + pad.value.t * curZoom.value },
);
function clampPan() {
  if (props.viewport) {
    if (bounds.value) {
      const c = clampOffset(pan, bounds.value, curZoom.value, size.value.width, size.value.height);
      pan.x = c.x;
      pan.y = c.y;
    }
  } else if (!zoomedIn.value) {
    pan.x = 0;
    pan.y = 0;
  } else {
    pan.x = Math.min(0, Math.max(hostWidth.value - mapSize.value.width, pan.x));
    pan.y = Math.min(0, Math.max(size.value.height - mapSize.value.height, pan.y));
  }
  // reported with the left/top pad added, so pages can turn a screen position into stage cm
  emit('pan', { ...offset.value });
}
function onStagePanEnd(event) {
  if (event.target !== stageRef.value?.getStage()) return;
  // the stage sits at the offset (pan + pad, see `pad`), so take the pad back off to get the pan
  if (props.viewport) {
    pan.x = event.target.x();
    pan.y = event.target.y();
    autoFit.value = false;
  } else {
    pan.x = event.target.x() - pad.value.l * curZoom.value;
    pan.y = event.target.y() - pad.value.t * curZoom.value;
  }
  clampPan();
  event.target.position({ ...offset.value });
}
watch([curZoom, hostWidth, () => props.frame?.width, () => props.frame?.height, mapSize], () => {
  if (!props.viewport) clampPan();
});
// An editor opens with the venue's corner at the top-left of the view (not the empty free room).
watch(
  () => Boolean(props.frame),
  (has) => {
    if (!has || !props.freeSpace) return;
    pan.x = -pad.value.l * curZoom.value;
    pan.y = -pad.value.t * curZoom.value;
    clampPan();
  },
  { immediate: true },
);

// --- Viewport mode (crew view): fit, wheel/trackpad, drag and pinch --------------------------------
// The view follows the content (fit) until the user pans or zooms it themselves; from then on a
// live change (gear moved, venue resized) leaves their view alone. The fit button refits and turns
// following back on.
const autoFit = ref(true);
// The two-finger pinch in progress (see onHostTouchStart), or null. Declared here, before the fit
// watcher, because that watcher runs immediately during setup and reads it.
let pinch = null;
function fitToContent() {
  autoFit.value = true;
  if (!bounds.value) return;
  const view = fitView(bounds.value, size.value.width, size.value.height, VIEW_MARGIN_PX);
  viewZoom.value = view.zoom;
  pan.x = view.offset.x;
  pan.y = view.offset.y;
  emit('pan', { ...offset.value });
}
// A live change mid-gesture does not refit (that would yank the map from under the finger; the
// gesture's end turns following off anyway). A view the user has moved is only re-clamped, so gear
// deleted or moved live can never leave it looking at empty space.
watch(
  [bounds, hostWidth, () => size.value.height],
  () => {
    if (!props.viewport) return;
    if (pinch || stageRef.value?.getStage()?.isDragging()) return;
    if (autoFit.value) fitToContent();
    else clampPan();
  },
  { immediate: true },
);
function applyView(view) {
  autoFit.value = false;
  viewZoom.value = view.zoom;
  pan.x = view.offset.x;
  pan.y = view.offset.y;
  clampPan();
}
// The host-relative px position of a client (page) point.
function hostPoint(clientX, clientY) {
  const r = host.value.getBoundingClientRect();
  return { x: clientX - r.left, y: clientY - r.top };
}
// Wheel: a pinch on a trackpad arrives as a wheel event with ctrlKey set, and a mouse wheel as line
// steps or whole-pixel vertical steps; both zoom about the pointer. A two-finger trackpad scroll
// sends pixel deltas, usually with a sideways part or fractions, and pans like a drag would. A mouse
// whose wheel reports whole pixels with no sideways part reads as a zoom, which is what a wheel on a
// map is expected to do.
function onWheel(event) {
  if (!props.viewport) return;
  event.preventDefault();
  const view = { zoom: curZoom.value, offset: { x: pan.x, y: pan.y } };
  const pinchGesture = event.ctrlKey || event.metaKey;
  const mouseWheel =
    event.deltaMode !== 0 || (event.deltaX === 0 && Number.isInteger(event.deltaY) && Math.abs(event.deltaY) >= 50);
  if (pinchGesture || mouseWheel) {
    // deltaMode 1 = lines, 2 = pages: turned into roughly the pixels they stand for
    const step = event.deltaY * (event.deltaMode === 1 ? 33 : event.deltaMode === 2 ? size.value.height : 1);
    applyView(zoomAround(view, Math.exp(-step * (pinchGesture ? 0.01 : 0.0015)), hostPoint(event.clientX, event.clientY)));
  } else {
    applyView({ zoom: view.zoom, offset: { x: view.offset.x - event.deltaX, y: view.offset.y - event.deltaY } });
  }
}
// Pinch: two fingers scale about their midpoint and move the view with it. Konva drags the stage
// with the first finger, so that drag is stopped as soon as a second one lands; lifting back to one
// finger does not restart it until the next touch, which avoids a jump to the remaining finger.
const touchInfo = (touches) => {
  const [a, b] = [touches[0], touches[1]];
  return {
    dist: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY),
    mid: hostPoint((a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2),
  };
};
function onHostTouchStart(event) {
  if (!props.viewport || event.touches.length !== 2) return;
  stageRef.value?.getStage()?.stopDrag();
  pinch = touchInfo(event.touches);
}
function onHostTouchMove(event) {
  if (!props.viewport || event.touches.length !== 2 || !pinch) return;
  event.preventDefault();
  const stage = stageRef.value?.getStage();
  if (stage?.isDragging()) stage.stopDrag();
  const now = touchInfo(event.touches);
  const scaled = zoomAround(
    { zoom: curZoom.value, offset: { x: pan.x, y: pan.y } },
    now.dist / Math.max(1, pinch.dist),
    pinch.mid,
  );
  applyView({
    zoom: scaled.zoom,
    offset: { x: scaled.offset.x + now.mid.x - pinch.mid.x, y: scaled.offset.y + now.mid.y - pinch.mid.y },
  });
  pinch = now;
}
function onHostTouchEnd(event) {
  if (event.touches.length < 2) pinch = null;
}

let observer = null;

const bg = computed(() => ($q.dark.isActive ? '#0C1114' : '#F5F5F5'));
const DOMAIN_FILL = { audio: '#2E7D32', lighting: '#8D6E00', video: '#00697F', power: '#8E0012', other: '#455A64' };
// A stageplot item is a plot_element on a job, or a plain device carrying element_type on a venue
// base rig. Presets (and their per-item overrides) are resolved at render time from the free-form
// attributes; a saved plot without preset_id still gets its old colour and a guessed icon.
const isStagePlotItem = (device) => isPlotElement(device) || !!device.attributes?.element_type;
// Resolve once per device, not once per shape in the template: a large plot re-renders on every
// pan/zoom frame, and guessing an icon walks the whole cue list for each legacy item.
const itemViews = computed(() => {
  const views = new Map();
  for (const device of props.devices) {
    if (!isStagePlotItem(device)) {
      // Gear created elsewhere is drawn like the "Add gear" preset it matches (icon and colour).
      const gear = gearPresetForDevice(device);
      if (gear?.iconId) {
        views.set(device.id, {
          icon: stagePlotIcon(gear.iconId),
          color: device.attributes?.color || gear.color,
          explicit: true, // the preset layout: icon over the label, as on placed gear
        });
      }
      continue;
    }
    views.set(
      device.id,
      resolveStagePlotItem(
        device,
        objectColor(device) || DOMAIN_FILL[device.domain] || DOMAIN_FILL.other,
        props.deviceHints?.[device.id] || '',
      ),
    );
  }
  return views;
});
const itemOf = (device) => itemViews.value.get(device.id) || null;
const fillFor = (device) => {
  const item = itemOf(device);
  // itemOf already received the full legacy colour fallback, so stageplot items (legacy or preset)
  // render with exactly the colour they had before, or their explicit override.
  if (item) return item.color;
  // gear with no icon of its own (a mixer, a camera ...) still takes its preset's colour
  const gear = gearPresetForDevice(device);
  if (gear) return device.attributes?.color || gear.color;
  return objectColor(device) || DOMAIN_FILL[device.domain] || DOMAIN_FILL.other;
};
const strokeFor = (device) => (needsBookingRequest(device) ? '#FFC107' : 'rgba(255,255,255,0.25)');

// Visual z-order only: a user can put a laptop "on" a desk by raising it. Items keep their own
// positions; a stable sort by stack_order means old plots (all 0) keep their original order.
// --- levels (#269) ----------------------------------------------------------------------------------
const levels = computed(() => levelChoices(props.surfaces));
const viewLevelRaw = ref(null);
// a level that is gone (its surface removed by a co-editor) falls back to All
const viewLevel = computed(() =>
  levels.value.some((l) => l.id === viewLevelRaw.value) ? viewLevelRaw.value : null,
);
const setViewLevel = (id) => (viewLevelRaw.value = id);
// the page draws the level map and the mode overlay for the same level (#269, phase 3)
watch(viewLevel, (id) => emit('view-level', id), { immediate: true });
const levelName = (id) => levels.value.find((l) => l.id === id)?.name || id;
const levelOf = (device) =>
  itemLevel(props.surfaces, ...venueSpotOf(device, props.frame, props.deviceScale), device.canvas_level);
const ghosted = (device) =>
  !!viewLevel.value && device.canvas_x_cm != null && levelOf(device) !== viewLevel.value;
const levelShapes = computed(() => {
  const id = viewLevel.value;
  if (!id) return [];
  const z = curZoom.value;
  const pts = (poly) => poly.flatMap(([x, y]) => [x * z, y * z]);
  const floor = props.surfaces.find((x) => x.id === id);
  const out = [];
  if (floor && id !== 'ground') {
    out.push({ key: 'level', points: pts(floor.polygon), closed: true, stroke: '#42A5F5', strokeWidth: 2, fill: 'rgba(66, 165, 245, 0.08)', listening: false });
  }
  // a solid floor over this level (checked at its middle) shuts that part of it
  for (const solid of props.surfaces) {
    if (solid.kind !== 'floor' || !solid.solid_below || solid.id === id) continue;
    const [cx, cy] = centroid(solid.polygon);
    const under = props.surfaces.find((x) => x.id === id && contains(x.polygon, cx, cy));
    if (!under || heightOn(under, cx, cy) >= heightOn(solid, cx, cy)) continue;
    out.push({
      key: `blocked-${solid.id}`,
      points: pts(solid.polygon),
      closed: true,
      fill: 'rgba(0, 0, 0, 0.45)',
      stroke: '#B0BEC5',
      strokeWidth: 1,
      dash: [4, 4],
      listening: false,
    });
  }
  return out;
});

const orderedDevices = computed(() =>
  [...props.devices].sort(
    (a, b) => (Number(a.attributes?.stack_order) || 0) - (Number(b.attributes?.stack_order) || 0),
  ),
);

// The icon is a 24x24 SVG path scaled into the box with a margin, drawn in white over the coloured
// rectangle. strokeScaleEnabled keeps the line weight constant regardless of the icon's scale.
const iconConfig = (device, item) => {
  if (!item) return null;
  const b = visibleBox(device);
  let side;
  let x;
  let y;
  if (item.explicit) {
    // a placed preset: icon in the upper 72%, label in the bottom quarter
    const area = b.h * 0.72;
    side = Math.min(b.w * 0.72, area);
    x = (b.w - side) / 2;
    y = (area - side) / 2;
  } else {
    // a legacy item keeps its original top-left label geometry (see the v-text below); the guessed
    // icon is a smaller badge in the remaining space so old plots look unchanged apart from it
    const top = Math.min(16, b.h * 0.35);
    side = Math.max(0, Math.min(b.w * 0.6, b.h - top - 2));
    x = (b.w - side) / 2;
    y = top + (b.h - top - side) / 2;
  }
  const scale = side / 24;
  return {
    data: item.icon,
    x,
    y,
    scaleX: scale,
    scaleY: scale,
    stroke: '#FFFFFF',
    strokeWidth: 1.6,
    strokeScaleEnabled: false,
    lineCap: 'round',
    lineJoin: 'round',
    opacity: 0.95,
    listening: false,
  };
};

// An explicit chevron at the top edge makes the FRONT of directional presets unambiguous even at
// small zoom; it rotates with the item's group, so the facing angle reads directly on the plot.
const frontConfig = (device, item) => {
  if (!item?.directional) return null;
  const b = boxFor(device, curZoom.value, props.deviceScale);
  const x = b.w / 2;
  return {
    points: [x - 7, 6, x, 1, x + 7, 6],
    stroke: '#FFFFFF',
    strokeWidth: 1.6,
    lineCap: 'round',
    lineJoin: 'round',
    listening: false,
  };
};

const origin = computed(() => ({ x: props.frame?.stageX || 0, y: props.frame?.stageY || 0 }));
const venueConfig = computed(() => ({
  x: 0,
  y: 0,
  width: props.frame.width * curZoom.value,
  height: props.frame.height * curZoom.value,
  fill: $q.dark.isActive ? '#0b1013' : '#ECEFF1',
  stroke: '#455a64',
  strokeWidth: 2,
  listening: false,
}));
const stageConfig = computed(() => ({
  x: props.frame.stageX * curZoom.value,
  y: props.frame.stageY * curZoom.value,
  width: props.frame.stageW * curZoom.value,
  height: props.frame.stageH * curZoom.value,
  fill: $q.dark.isActive ? '#0f161a' : '#FAFAFA',
  stroke: '#37474f',
  strokeWidth: 2,
  listening: false,
}));
// Stairs, drawn on the floor wherever they were placed. Each tread is a little darker than the one
// above it so the descent reads at a glance in 2D; the label gives step count and deck height.
const treadRects = computed(() =>
  (props.frame?.stairs || []).flatMap((stair) =>
    stairTreads(stair).map((tr, i) => ({
      x: (tr.x + origin.value.x) * curZoom.value,
      y: (tr.y + origin.value.y) * curZoom.value,
      width: tr.w * curZoom.value,
      height: tr.h * curZoom.value,
      fill: $q.dark.isActive
        ? `rgba(144, 164, 174, ${0.18 + (i / stair.steps) * 0.3})`
        : `rgba(96, 125, 139, ${0.15 + (i / stair.steps) * 0.3})`,
      stroke: '#546e7a',
      strokeWidth: 1,
      listening: false,
    })),
  ),
);
const treadLabels = computed(() =>
  (props.frame?.stairs || []).map((stair) => ({
    id: stair.id,
    x: (stair.x + origin.value.x) * curZoom.value + 3,
    y: (stair.y + origin.value.y) * curZoom.value + 3,
    width: Math.max(10, stair.w * curZoom.value - 6),
    text: t('workspace.stairLabel', { n: stair.steps, h: props.frame.deckHeight }),
    fontSize: 11,
    fill: $q.dark.isActive ? '#cfd8dc' : '#263238',
    listening: false,
  })),
);
// A drawn footprint replaces the rectangular venue outline with the polygon the user traced.
const footprintLine = computed(() => {
  const poly = props.frame?.footprintPolygon;
  if (props.frame?.footprintShape !== 'custom_polygon' || !poly || poly.length < 3) return null;
  return {
    points: poly.flatMap(([x, y]) => [x * curZoom.value, y * curZoom.value]),
    closed: true,
    fill: 'rgba(69, 90, 100, 0.06)',
    stroke: '#455a64',
    strokeWidth: 2,
    dash: [8, 4],
    listening: false,
  };
});
// A drawn stage outline (stage-relative cm) replaces the rectangular stage box.
const stageLine = computed(() => {
  const poly = props.frame?.stagePolygon;
  if (props.frame?.stageShape !== 'custom_polygon' || !poly || poly.length < 3) return null;
  return {
    points: poly.flatMap(([x, y]) => [(x + origin.value.x) * curZoom.value, (y + origin.value.y) * curZoom.value]),
    closed: true,
    fill: $q.dark.isActive ? 'rgba(15, 22, 26, 0.6)' : 'rgba(255, 255, 255, 0.6)',
    stroke: '#37474f',
    strokeWidth: 2,
    listening: false,
  };
});
const coverageConfig = computed(() => ({
  image: props.coverageImage,
  x: 0,
  y: 0,
  width: props.frame.width * curZoom.value,
  height: props.frame.height * curZoom.value,
  listening: false,
}));
// The mode grid is sampled over venue width x height from the same origin as the level grid, so
// both maps stretch over the identical rectangle and can be shown together.
const pressureConfig = computed(() => ({ ...coverageConfig.value, image: props.pressureImage }));
// Camera and projector views arrive in stage-relative cm; they are drawn at the stage offset.
const shapeLines = computed(() =>
  props.shapes.map((shape) => ({
    id: shape.id,
    config: {
      points: shape.points.flatMap(([x, y]) => [(x + origin.value.x) * curZoom.value, (y + origin.value.y) * curZoom.value]),
      closed: shape.closed,
      fill: shape.fill,
      stroke: shape.stroke,
      strokeWidth: shape.strokeWidth,
      dash: shape.dash,
      listening: false,
    },
  })),
);
const toPx = (points) =>
  points.flatMap(([x, y]) => [(x + origin.value.x) * curZoom.value, (y + origin.value.y) * curZoom.value]);
const wayLines = computed(() =>
  props.cableways.map((way) => ({
    id: way.id,
    config: { points: toPx(way.points), stroke: '#ffb300', strokeWidth: 6, opacity: 0.35, lineCap: 'round', lineJoin: 'round', listening: false },
  })),
);
const cableLines = computed(() =>
  props.cables
    .filter((c) => c.placed && !c.hidden)
    .map((c) => ({
      id: c.key,
      config: {
        points: toPx(c.points),
        // device-to-device runs take their signal's colour (dSnake green, DMX yellow, power red) so they
        // read apart from the grey patch cables.
        stroke:
          c.key === props.activeCableKey
            ? '#ffb300'
            : c.kind === 'dsnake' || c.kind === 'run'
              ? SIGNAL_COLOR[c.signal] || SIGNAL_COLOR.data
              : '#b0bec5',
        strokeWidth: c.key === props.activeCableKey ? 3 : 2,
        dash: c.mode === 'direct' ? [8, 6] : undefined,
        lineCap: 'round',
        lineJoin: 'round',
        listening: false,
      },
    })),
);
const draftLine = computed(() =>
  props.drawing && props.drawPoints.length
    ? { points: toPx(props.drawPoints), stroke: '#ffb300', strokeWidth: 3, dash: [6, 4], listening: false }
    : null,
);

// While a cableway is being drawn a click on the map adds a point (stage-relative cm).
// --- Measuring ---------------------------------------------------------------------------------
// Rulers, the two-point measure tool and the distance guides are view aids kept inside the canvas,
// so the job workspace, the base rig and the crew view all get them without wiring.
const showRulers = ref(true);
const showDistances = ref(false);
const measureMode = ref(false);
// the two picked things, each a rect {x, y, w, h} in stage-relative cm (a point has w = h = 0)
const measureA = ref(null);
const measureB = ref(null);

function toggleMeasure() {
  measureMode.value = !measureMode.value;
  measureA.value = null;
  measureB.value = null;
}
// The first pick starts a measurement, the second completes it, a third starts over.
function pickMeasure(rect) {
  if (!measureA.value || measureB.value) {
    measureA.value = rect;
    measureB.value = null;
  } else {
    measureB.value = rect;
  }
}
function onDeviceClick(device) {
  if (measureMode.value) {
    pickMeasure(rectOf(device));
    return;
  }
  emit('select', device.id);
}

const px = (cm) => ({ x: (cm[0] + origin.value.x) * curZoom.value, y: (cm[1] + origin.value.y) * curZoom.value });
const guideLabel = (at, text, color) => ({
  x: at.x + 4,
  y: at.y + 2,
  text,
  fontSize: 11,
  fontStyle: 'bold',
  fill: color,
  listening: false,
});

const measureShape = computed(() => {
  const a = measureA.value;
  if (!a) return null;
  const b = measureB.value;
  const dot = (p) => ({ x: p.x, y: p.y, radius: 4, fill: '#FFB300', listening: false });
  if (!b) return { line: { points: [], listening: false }, dots: [dot(px([a.x + a.w / 2, a.y + a.h / 2]))], label: null };
  const link = shortestLink(a, b);
  const from = px(link.from);
  const to = px(link.to);
  return {
    line: { points: [from.x, from.y, to.x, to.y], stroke: '#FFB300', strokeWidth: 2, dash: [6, 4], listening: false },
    dots: [dot(from), dot(to)],
    label: guideLabel(
      { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 },
      `${formatLength(link.cm)} (${t('workspace.centreToCentre')} ${formatLength(link.centre)})`,
      '#FFB300',
    ),
  };
});

// The guides for the selected item: the straight distance in each direction to whatever is nearest,
// the stage edge, a stair end or another item (colour says which). Only horizontal / vertical
// lines are drawn, like a tape measure on the floor; see neighbourGaps.
const GUIDE_COLOR = { stage: '#FFB74D', stairs: '#BA68C8', item: '#26C6DA' };
const gapMarks = computed(() => {
  if (!showDistances.value || !props.frame || !props.selectedId) return [];
  const f = props.frame;
  const sel = props.devices.find((d) => d.id === props.selectedId);
  if (!sel || sel.canvas_x_cm == null || sel.canvas_y_cm == null) return [];
  const stagePoints =
    f.stageShape === 'custom_polygon' && f.stagePolygon.length >= 3
      ? f.stagePolygon
      : rectPolygon({ x: 0, y: 0, w: f.stageW, h: f.stageH });
  const targets = [
    { kind: 'stage', points: stagePoints },
    ...(f.stairs || []).map((st) => ({ kind: 'stairs', points: rectPolygon(st) })),
    ...props.devices
      .filter((d) => d.id !== sel.id && d.canvas_x_cm != null && d.canvas_y_cm != null)
      .map((d) => ({ kind: 'item', points: rectPolygon(rectOf(d)) })),
  ];
  return neighbourGaps(rectOf(sel), targets).map((g) => {
    const color = GUIDE_COLOR[g.kind];
    const from = px(g.from);
    const to = px(g.to);
    return {
      line: { points: [from.x, from.y, to.x, to.y], stroke: color, strokeWidth: 1.5, dash: [4, 3], listening: false },
      label: guideLabel({ x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 }, formatLength(g.cm), color),
    };
  });
});

// Rulers: a thin band with a tick and a label every `step` cm along the top and left edge. Labels
// are in the venue's own coordinates (0 at its top-left corner), the same ones audience points use;
// the green tick marks where the stage's 0 sits, which is the origin gear positions count from.
const RULER_PX = 14;
// The rulers are pinned to the visible top and left edge of the view (the stage is shifted by pan and
// pad, so that edge sits at -(pan + pad) in the shapes' own coordinates) and re-label as you pan.
const viewOrigin = computed(() => ({ x: -offset.value.x, y: -offset.value.y }));
const rulerBands = computed(() => {
  const dark = $q.dark.isActive;
  const fill = dark ? 'rgba(12, 17, 20, 0.82)' : 'rgba(245, 245, 245, 0.88)';
  const { x, y } = viewOrigin.value;
  return {
    top: { x, y, width: size.value.width, height: RULER_PX, fill, listening: false },
    left: { x, y, width: RULER_PX, height: size.value.height, fill, listening: false },
  };
});
const rulerTicks = computed(() => {
  const lines = [];
  const labels = [];
  if (!props.frame) return { lines, labels };
  const step = tickStep(curZoom.value);
  const ink = $q.dark.isActive ? '#90a4ae' : '#546e7a';
  const text = (v) => (step >= 100 ? `${v / 100}m` : `${v}`);
  const { x: x0, y: y0 } = viewOrigin.value;
  const mark = (id, points, color = ink) =>
    lines.push({ id, config: { points, stroke: color, strokeWidth: 1, listening: false } });
  // ticks at multiples of `step` in venue cm across the visible part of each ruler
  const leftCm = x0 / curZoom.value;
  for (let v = Math.ceil(leftCm / step) * step; v <= leftCm + size.value.width / curZoom.value; v += step) {
    const x = v * curZoom.value;
    mark(`tx${v}`, [x, y0, x, y0 + RULER_PX - 3]);
    labels.push({ id: `lx${v}`, config: { x: x + 2, y: y0 + 1, text: text(v), fontSize: 9, fill: ink, listening: false } });
  }
  const topCm = y0 / curZoom.value;
  for (let v = Math.ceil(topCm / step) * step; v <= topCm + size.value.height / curZoom.value; v += step) {
    const y = v * curZoom.value;
    // the first label of the left ruler would sit under the top ruler
    if (y - y0 < RULER_PX) continue;
    mark(`ty${v}`, [x0, y, x0 + RULER_PX - 3, y]);
    labels.push({ id: `ly${v}`, config: { x: x0 + 1, y: y + 1, text: text(v), fontSize: 9, fill: ink, listening: false } });
  }
  const sx = props.frame.stageX * curZoom.value;
  const sy = props.frame.stageY * curZoom.value;
  mark('sx', [sx, y0, sx, y0 + RULER_PX], '#35A853');
  mark('sy', [x0, sy, x0 + RULER_PX, sy], '#35A853');
  return { lines, labels };
});

function onStageClick(event) {
  if (measureMode.value) {
    // any empty spot is measurable too (an edge of the stage, a wall); gear picks go via onDeviceClick
    if (event.target !== stageRef.value?.getStage()) return;
    const pos = stageRef.value.getStage().getRelativePointerPosition();
    pickMeasure({ x: pos.x / curZoom.value - origin.value.x, y: pos.y / curZoom.value - origin.value.y, w: 0, h: 0 });
    return;
  }
  const drawingAny = props.drawing || props.audienceDrawing || props.rerouting;
  if (!drawingAny || event.target !== stageRef.value?.getStage()) return;
  const pos = stageRef.value.getStage().getRelativePointerPosition();
  if (props.audienceDrawing) {
    // the audience area is in venue coordinates: no stage offset
    emit('audience-point', [Math.round(pos.x / curZoom.value), Math.round(pos.y / curZoom.value)]);
    return;
  }
  const cm = [Math.round(pos.x / curZoom.value - origin.value.x), Math.round(pos.y / curZoom.value - origin.value.y)];
  emit(props.rerouting ? 'reroute-point' : 'draw-point', cm);
}

const audienceDraftLine = computed(() =>
  props.audienceDrawing && props.audienceDraft.length
    ? {
        points: props.audienceDraft.flatMap(([x, y]) => [x * curZoom.value, y * curZoom.value]),
        stroke: '#e53935',
        strokeWidth: 3,
        dash: [6, 4],
        listening: false,
      }
    : null,
);

const audienceLine = computed(() => {
  const polygon = props.frame?.audience || [];
  if (!props.showAudience || polygon.length < 3) return null;
  return {
    points: polygon.flatMap(([x, y]) => [x * curZoom.value, y * curZoom.value]),
    closed: true,
    fill: 'rgba(229, 57, 53, 0.12)',
    stroke: '#e53935',
    strokeWidth: 2,
    dash: [10, 6],
    listening: false,
  };
});
const outletMarks = computed(() =>
  props.showOutlets
    ? props.outlets.map((o) => ({
        id: o.id,
        x: (origin.value.x + o.x_cm) * curZoom.value,
        y: (origin.value.y + o.y_cm) * curZoom.value,
        label: o.name || o.connector || '',
      }))
    : [],
);

const box = (device) => boxFor(device, curZoom.value, props.deviceScale);
// The outlet icon inside the marker's round plate: scaled so its own circle fills the marker.
const outletIconConfig = (radius) => {
  const side = radius * 2.1;
  return {
    data: stagePlotIcon('outlet'),
    x: -side / 2,
    y: -side / 2,
    scaleX: side / 24,
    scaleY: side / 24,
    stroke: '#5D4037',
    strokeWidth: 1.2,
    strokeScaleEnabled: false,
    lineCap: 'round',
    lineJoin: 'round',
    listening: false,
  };
};

// The box as it is seen: its sides swapped when it is turned about a quarter turn (isSidewaysTurn).
const visibleBox = (device) => {
  const { w, h } = box(device);
  return isSidewaysTurn(device.canvas_rotation) ? { w: h, h: w } : { w, h };
};
// Turns the icon + label group back about the box centre (see uprightTurn in utils/workspace.js). The
// group is laid out in the seen box (visibleBox) whose centre is the centre of the real box.
const uprightConfig = (device) => {
  const { w, h } = box(device);
  const seen = visibleBox(device);
  return {
    x: w / 2,
    y: h / 2,
    offsetX: seen.w / 2,
    offsetY: seen.h / 2,
    rotation: uprightTurn(device.canvas_rotation),
  };
};
const center = (device) => {
  const [x, y] = centerOf(device, curZoom.value, props.deviceScale);
  return [x + origin.value.x * curZoom.value, y + origin.value.y * curZoom.value];
};
// Cable ends resolve against the drawn devices and the element anchors; anchors come last so an
// element's position wins where a device is only drawn through its element.
const placed = computed(
  () => new Map([...props.devices, ...props.anchors].map((d) => [d.id, d])),
);
// The power layer, in canvas pixels: only what has both ends drawn (a node not on the plot yet is
// offered under "Not on the plot"; an outlet hidden with its layer has no link).
const powerHover = ref(null);
const powerStroke = (device) => {
  const node = props.power?.nodes?.get(device.id);
  return node ? POWER_STATUS_COLOR[node.status] || POWER_STATUS_COLOR.unpowered : null;
};
const powerShapes = computed(() => {
  const p = props.power;
  if (!p) return null;
  const at = (id) => placed.value.get(id);
  const outletAt = new Map(outletMarks.value.map((o) => [o.id, [o.x, o.y]]));
  const colour = (status) => POWER_STATUS_COLOR[status] || POWER_STATUS_COLOR.unpowered;
  const runs = p.runs
    .filter((r) => at(r.src) && at(r.dst))
    .map((r) => {
      const [ax, ay] = center(at(r.src));
      const [bx, by] = center(at(r.dst));
      const shown = r.label && (powerHover.value === r.id || props.selectedId === r.src || props.selectedId === r.dst);
      return {
        id: r.id,
        // hoverable for its label, except while a click must reach the stage (drawing a cableway or
        // the audience, rerouting, measuring)
        line: {
          points: [ax, ay, bx, by],
          stroke: colour(r.status),
          strokeWidth: 3,
          hitStrokeWidth: 14,
          opacity: 0.9,
          listening: !(props.drawing || props.rerouting || props.audienceDrawing || measureMode.value),
        },
        label: shown ? { x: (ax + bx) / 2 + 4, y: (ay + by) / 2 + 4, text: r.label } : null,
      };
    });
  const loads = p.loads
    .filter((l) => at(l.src) && at(l.dst))
    .map((l) => ({
      id: l.id,
      line: { points: [...center(at(l.src)), ...center(at(l.dst))], stroke: colour(l.status), strokeWidth: 1, opacity: 0.6, dash: [4, 3], listening: false },
    }));
  const outletLinks = p.outletLinks
    .filter((o) => outletAt.has(o.outletId) && at(o.dst))
    .map((o) => ({
      id: o.id,
      line: { points: [...outletAt.get(o.outletId), ...center(at(o.dst))], stroke: '#F9A825', strokeWidth: 2, dash: [6, 4], listening: false },
    }));
  const badges = [];
  for (const [id, node] of p.nodes) {
    const device = props.devices.find((d) => d.id === id);
    if (!device) continue;
    badges.push({
      id,
      name: node.name,
      status: node.status,
      color: colour(node.status),
      text: node.percent != null && !['unpowered', 'unrated'].includes(node.status) ? `${Math.round(node.percent)} %` : t(`workspace.status.${node.status}`, node.status),
      x: (device.canvas_x_cm + origin.value.x) * curZoom.value,
      y: (device.canvas_y_cm + origin.value.y) * curZoom.value - 16,
    });
  }
  return { runs, loads, outletLinks, badges };
});
// The rigging layer, in canvas pixels. A tie needs its load drawn on the plot; a load that is not
// is listed in the inspector instead, never placed for the user.
const riggingHover = ref(null);
const riggingShapes = computed(() => {
  const r = props.rigging;
  if (!r) return null;
  const pxOf = ([x, y]) => [(x + origin.value.x) * curZoom.value, (y + origin.value.y) * curZoom.value];
  // a click must reach the stage while a tool draws or measures
  const listening = !(props.drawing || props.rerouting || props.audienceDrawing || measureMode.value);
  const editable = !props.readonly && listening && !props.connectMode;
  const byId = new Map();
  const handles = [];
  const shapes = r.shapes.map((shape) => {
    const pts = shape.points.map(pxOf);
    const color = RIGGING_STATUS_COLOR[shape.status] || RIGGING_STATUS_COLOR.unrated;
    const selected = props.selectedId === shape.id;
    const [x0, y0] = pts[0];
    const trim = shape.trimCm != null && shape.trimCm !== '' ? ` · ${t('rigging.trimShort', { cm: shape.trimCm })}` : '';
    const out = {
      id: shape.id,
      kind: shape.kind,
      name: shape.name,
      status: shape.status,
      color,
      pts,
      line:
        shape.kind === 'line'
          ? {
              points: pts.flat(),
              stroke: color,
              strokeWidth: selected ? 8 : 6,
              lineCap: 'round',
              hitStrokeWidth: 16,
              opacity: 0.9,
              shadowColor: selected ? '#FFFFFF' : undefined,
              shadowBlur: selected ? 6 : 0,
              listening,
            }
          : null,
      marker:
        shape.kind === 'point'
          ? {
              x: x0,
              y: y0,
              radius: 8,
              stroke: color,
              strokeWidth: 4,
              fill: selected ? '#FFFFFF' : '#263238',
              listening,
              // a hang point is its own handle: dragged when selected
              draggable: editable && selected,
            }
          : null,
      nameLabel: { x: x0 + 8, y: y0 - 22, text: `${shape.name}${trim}` },
      loadLabel:
        selected || riggingHover.value === shape.id
          ? { x: x0 + 8, y: y0 + 8, text: shape.text }
          : null,
    };
    if (shape.kind === 'line' && selected && editable) {
      pts.forEach(([x, y], index) =>
        handles.push({
          id: shape.id,
          index,
          config: { x, y, radius: 7, fill: '#FFFFFF', stroke: color, strokeWidth: 3, draggable: true },
        }),
      );
    }
    byId.set(shape.id, out);
    return out;
  });
  const ties = [];
  for (const tie of r.ties) {
    const shape = byId.get(tie.pointId);
    const load = placed.value.get(tie.loadId);
    if (!shape || !load) continue;
    const at = center(load);
    const meet = shape.kind === 'line' ? nearestOnSegment(at, shape.pts[0], shape.pts[1]) : shape.pts[0];
    ties.push({
      id: tie.id,
      line: { points: [...at, ...meet], stroke: shape.color, strokeWidth: 1, dash: [3, 3], opacity: 0.8, listening: false },
    });
  }
  return { shapes, ties, handles };
});
function onRiggingClick(id) {
  if (measureMode.value) return;
  emit('select', id);
}
// A truss end or a hang point dragged: saved as the rigging point's shape (stage-relative cm).
function onRiggingEndDrop(id, index, event) {
  emit('move-rigging', {
    id,
    index,
    x: Math.round(event.target.x() / curZoom.value - origin.value.x),
    y: Math.round(event.target.y() / curZoom.value - origin.value.y),
  });
}
const lines = computed(() =>
  (props.showLinks ? props.edges : [])
    .filter((e) => placed.value.has(e.src_device_id) && placed.value.has(e.dst_device_id))
    .map((e) => {
      const a = placed.value.get(e.src_device_id);
      const b = placed.value.get(e.dst_device_id);
      return {
        id: e.id,
        color: SIGNAL_COLOR[e.signal] || SIGNAL_COLOR.data,
        points: [...center(a), ...center(b)],
      };
    }),
);


function startLink(device) {
  if (!props.connectMode) return;
  link.from = device;
  link.points = [...center(device), ...center(device)];
}

function onMove() {
  const hasLevel = !!(props.coverageImage && props.coverage);
  const hasModes = !!(props.pressureImage && props.pressure);
  // Konva inverts the stage transform on every pointer event; skip that work when there is
  // neither a link being drawn nor a map to read.
  if (!link.from && !hasLevel && !hasModes) return;
  const stage = stageRef.value?.getStage();
  const pos = stage?.getRelativePointerPosition();
  if (link.from && pos) link.points = [...center(link.from), pos.x, pos.y];
  // The stage draws the venue from (0,0) with the frame scaled by `zoom`, so a relative pointer
  // position divided by the zoom is the venue-centimetre point both grids were sampled at.
  if ((!hasLevel && !hasModes) || !pos || !props.frame) {
    probe.value = null;
    return;
  }
  const xCm = pos.x / curZoom.value;
  const yCm = pos.y / curZoom.value;
  const level = hasLevel ? levelAt(props.coverage, xCm, yCm) : null;
  const mode = hasModes ? pressureAt(props.pressure, xCm, yCm) : null;
  if (!level && !mode) {
    probe.value = null;
    return;
  }
  const screen = stage.getPointerPosition();
  probe.value = {
    // each grid keeps its own cell centre; they can differ if their cell sizes ever diverge
    db: level ? level.db : undefined,
    level_cm: { x: level?.x_cm ?? xCm, y: level?.y_cm ?? yCm },
    pressure: mode ? mode.value : undefined,
    mode_cm: { x: mode?.x_cm ?? xCm, y: mode?.y_cm ?? yCm },
    left: (screen?.x ?? pos.x) + 12,
    top: (screen?.y ?? pos.y) + 12,
  };
}

function onLeave() {
  probe.value = null;
}

function onTouchEnd() {
  endLink();
  // a finger lifting off the screen has no mouseleave, so hide the readout explicitly
  probe.value = null;
}

function endLink() {
  if (!link.from) return;
  const stage = stageRef.value.getStage();
  const pos = stage.getPointerPosition() || { x: link.points[2], y: link.points[3] };
  const hit = stage.getIntersection(pos);
  // The label sits in a nested (id-less) upright group inside the device group, so climb to the
  // nearest ancestor that carries an id rather than trusting the direct parent.
  let owner = hit?.getParent();
  while (owner && !owner.id() && owner.getParent()) owner = owner.getParent();
  const targetId = owner?.id();
  const fromId = link.from.id;
  link.from = null;
  if (targetId && targetId !== fromId) emit('connect', { srcId: fromId, dstId: targetId });
}

// An outlet dragged to a new spot is saved on the venue (stage-relative cm, like gear).
function onOutletDrop(outlet, event) {
  emit('move-outlet', {
    id: outlet.id,
    x: Math.round(event.target.x() / curZoom.value - origin.value.x),
    y: Math.round(event.target.y() / curZoom.value - origin.value.y),
  });
}

// `level` is set only when the drop takes the item off its explicit level (null = back to auto),
// so a drag never leaves balcony gear floating or puts ground gear under the deck.
function onDrop(device, event) {
  const x = Math.round(event.target.x() / curZoom.value - origin.value.x);
  const y = Math.round(event.target.y() / curZoom.value - origin.value.y);
  const moved = { ...device, canvas_x_cm: x, canvas_y_cm: y };
  const level = levelAfterMove(
    props.surfaces,
    ...venueSpotOf(moved, props.frame, props.deviceScale),
    device.canvas_level,
  );
  emit('move', { id: device.id, x, y, ...(level === undefined ? {} : { level }) });
}

onMounted(() => {
  const fit = () => {
    const before = hostWidth.value;
    hostWidth.value = Math.max(280, host.value?.clientWidth || 800);
    // the page decides whether to refit the zoom to the new width (see JobWorkspacePage)
    if (hostWidth.value !== before) emit('resize', hostWidth.value);
  };
  fit();
  observer = new ResizeObserver(fit);
  observer.observe(host.value);
});
onBeforeUnmount(() => observer?.disconnect());

// The channel badge and list of each drawn plot item (issue #325), in px. The badge sits centred
// on the top of the item's footprint (its upright bounding box, so a rotated item's badge never
// overlaps it), the list centred under it; fixed font sizes keep them readable at any zoom.
const BADGE_FONT = 10;
const LIST_FONT = 9;
const channelMarks = computed(() => {
  if (!props.channelInfo) return [];
  const out = [];
  for (const device of props.devices) {
    const info = props.channelInfo.get(device.id);
    if (!info || !isPlotElement(device) || device.canvas_x_cm == null) continue;
    const r = rectOf(device);
    const cx = (r.x + r.w / 2 + origin.value.x) * curZoom.value;
    const top = (r.y + origin.value.y) * curZoom.value;
    const bottom = (r.y + r.h + origin.value.y) * curZoom.value;
    const opacity = ghosted(device) ? 0.25 : 1;
    // Konva cannot centre a label on its own: offset it by its (estimated) width. Both sit on the
    // same dark tag, so they read on the light and the dark plot alike.
    const width = info.badge.length * BADGE_FONT * 0.58 + 8;
    const longest = Math.max(0, ...info.lines.map((l) => l.length));
    const listWidth = longest * LIST_FONT * 0.56 + 8;
    out.push({
      id: device.id,
      lines: info.lines.length,
      badge: { x: cx, y: top - BADGE_FONT - 6, offsetX: width / 2, opacity, listening: false },
      tag: { fill: 'rgba(12, 17, 20, 0.85)', cornerRadius: 3 },
      text: { text: info.badge, fontSize: BADGE_FONT, fontStyle: 'bold', padding: 3, fill: '#FFFFFF' },
      list: info.lines.length ? { x: cx, y: bottom + 3, offsetX: listWidth / 2, opacity, listening: false } : null,
      listText: { text: info.lines.join('\n'), fontSize: LIST_FONT, lineHeight: 1.2, padding: 3, fill: '#FFFFFF' },
    });
  }
  return out;
});

// Bring a device into view (issue #324: a channel row picked in the list selects its item, and the
// plot then shows it). The map has three ways of being "in view", one per layout:
// - viewport mode (crew view) and a zoomed-in editor own their view: centre the item by moving
//   `pan`, then clamp as a drag would, so the map never shows empty space past its edge;
// - otherwise the map is drawn at full size and the host scrolls sideways while the page scrolls
//   down, so scroll the host to centre it and the page only if the item is off screen.
// Does nothing for an id that is not drawn (an unplaced item).
function bringIntoView(id) {
  const device = props.devices.find((d) => d.id === id);
  if (!device || !host.value) return;
  const r = rectOf(device);
  const cx = (r.x + r.w / 2 + origin.value.x) * curZoom.value;
  const cy = (r.y + r.h / 2 + origin.value.y) * curZoom.value;
  if (props.viewport) {
    pan.x = size.value.width / 2 - cx;
    pan.y = size.value.height / 2 - cy;
    autoFit.value = false;
    clampPan();
  } else if (zoomedIn.value) {
    pan.x = size.value.width / 2 - cx - pad.value.l * curZoom.value;
    pan.y = size.value.height / 2 - cy - pad.value.t * curZoom.value;
    clampPan();
  } else {
    host.value.scrollLeft = Math.max(0, offset.value.x + cx - host.value.clientWidth / 2);
  }
  const top = host.value.getBoundingClientRect().top + offset.value.y + cy;
  if (top < 0 || top > window.innerHeight) {
    window.scrollBy({ top: top - window.innerHeight / 2, behavior: 'smooth' });
  }
}
defineExpose({ bringIntoView });
</script>

<style scoped>
.canvas-host {
  position: relative;
  width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  border-radius: 4px;
  touch-action: none;
}
.coverage-probe {
  position: absolute;
  z-index: 3;
  pointer-events: none;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 12px;
  white-space: nowrap;
  color: #fff;
  background: rgba(12, 17, 20, 0.85);
  border: 1px solid rgba(255, 255, 255, 0.2);
}
.canvas-tools {
  position: absolute;
  top: 18px;
  right: 6px;
  z-index: 2;
  display: flex;
  gap: 4px;
}
/* the viewport-mode window is panned inside the canvas, never scrolled */
.canvas-host.viewport-mode {
  overflow: hidden;
  /* the map handles drags and pinches itself; without this the browser may start scrolling or
     pinch-zooming the page before Konva's drag (dragDistance 4) takes over a one-finger pan */
  touch-action: none;
}
.hand-cursor :deep(canvas) {
  cursor: grab;
}
</style>
