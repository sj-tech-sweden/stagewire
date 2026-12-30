<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('placement.view3dTitle')"
    maximized
    closable
    data-testid="viewer-3d-dialog"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="start"
    @hide="stop"
  >
    <div class="fit column no-wrap">
      <!-- below the title, not beside it: on a phone they would squeeze it -->
      <div class="row items-center q-gutter-x-md q-mb-sm">
        <q-toggle
          v-model="showRoofs"
          dense
          :label="t('placement.roofs')"
          data-testid="viewer-3d-roofs"
        />
        <q-toggle
          v-model="showWalls"
          dense
          :label="t('placement.walls')"
          data-testid="viewer-3d-walls"
        >
          <q-tooltip>{{ t('placement.wallsHint') }}</q-tooltip>
        </q-toggle>
        <q-toggle
          v-if="jobId && live.fixtures.value.length"
          :model-value="live.on.value"
          dense
          color="amber"
          :label="t('liveLight.toggle')"
          data-view-ok
          data-testid="viewer-3d-live"
          @update:model-value="setLive"
        >
          <q-tooltip>{{ t('liveLight.toggleHint') }}</q-tooltip>
        </q-toggle>
        <q-toggle
          v-if="live.fixtures.value.length && !placedPerformers"
          v-model="people"
          dense
          :label="t('liveLight.people')"
          data-view-ok
          data-testid="viewer-3d-people"
        >
          <q-tooltip>{{ t('liveLight.peopleHint') }}</q-tooltip>
        </q-toggle>
        <q-btn
          v-if="live.fixtures.value.length"
          flat
          dense
          no-caps
          icon="palette"
          :color="look ? 'amber' : undefined"
          :label="t('looks.button')"
          data-view-ok
          data-testid="viewer-3d-looks"
          @click="toggleLooks"
        >
          <q-tooltip>{{ t('looks.buttonHint') }}</q-tooltip>
        </q-btn>
        <q-btn-dropdown
          v-if="jobId && live.fixtures.value.length && (recordings.length || auth.canEdit)"
          flat
          dense
          no-caps
          icon="movie"
          :color="recorder.playing.value ? 'amber' : undefined"
          :label="t('dmxRecord.button')"
          data-view-ok
          data-testid="viewer-3d-recordings"
        >
          <q-list
            dense
            style="min-width: 260px"
          >
            <q-item-label header>
              {{ t('dmxRecord.title') }}
            </q-item-label>
            <q-item
              v-if="!recordings.length"
              class="text-grey-6"
            >
              <q-item-section>{{ t('dmxRecord.none') }}</q-item-section>
            </q-item>
            <q-item
              v-for="r in recordings"
              :key="r.id"
              v-close-popup
              clickable
              data-testid="viewer-3d-recording"
              @click="playRecording(r)"
            >
              <q-item-section avatar>
                <q-icon :name="recorder.playing.value?.id === r.id ? 'stop' : 'play_arrow'" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ r.name }}</q-item-label>
                <q-item-label caption>
                  {{ clock(r.duration_ms) }} · {{ r.universes.map((u) => `U${u}`).join(', ') }}
                </q-item-label>
              </q-item-section>
              <q-item-section
                v-if="auth.canEdit"
                side
              >
                <q-btn
                  flat
                  dense
                  round
                  size="sm"
                  icon="delete"
                  data-edit
                  :aria-label="t('workspace.remove')"
                  @click.stop="deleteRecording(r)"
                />
              </q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn-dropdown
          flat
          dense
          no-caps
          icon="videocam"
          :label="t('camera3d.button')"
          data-view-ok
          data-testid="viewer-3d-camera"
        >
          <q-list dense>
            <q-item
              v-for="name in CAMERA_PRESETS"
              :key="name"
              v-close-popup
              clickable
              :data-testid="`viewer-3d-camera-${name}`"
              @click="setCamera(name)"
            >
              <q-item-section>{{ t(`camera3d.preset.${name}`) }}</q-item-section>
            </q-item>
            <q-separator />
            <q-item
              v-close-popup
              clickable
              data-testid="viewer-3d-snapshot"
              @click="saveImage"
            >
              <q-item-section avatar>
                <q-icon name="photo_camera" />
              </q-item-section>
              <q-item-section>{{ t('camera3d.saveImage') }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-toggle
          v-if="modelsAvailable || gdtfAvailable || plotModelsAvailable"
          v-model="showModels"
          dense
          :label="t('placement.models3d')"
          data-testid="viewer-3d-models"
        >
          <q-tooltip>{{ t('placement.models3dHint') }}</q-tooltip>
        </q-toggle>
        <!-- How much the view draws: Auto follows the device and the rig (utils/frameRate.js) -->
        <q-btn-dropdown
          flat
          dense
          no-caps
          icon="tune"
          :label="t('viewDetail.button', { level: t(`viewDetail.${detail}`) })"
          data-view-ok
          data-testid="viewer-3d-detail"
        >
          <q-list dense>
            <q-item
              v-for="choice in ['auto', 'high', 'medium', 'low']"
              :key="choice"
              v-close-popup
              clickable
              :active="detailChoice === choice"
              :data-testid="`viewer-3d-detail-${choice}`"
              @click="detailChoice = choice"
            >
              <q-item-section>
                <q-item-label>{{ choice === 'auto' ? t('viewDetail.auto', { level: t(`viewDetail.${autoDetail}`) }) : t(`viewDetail.${choice}`) }}</q-item-label>
                <q-item-label caption>
                  {{ t(`viewDetail.${choice}Hint`) }}
                </q-item-label>
              </q-item-section>
            </q-item>
            <q-separator />
            <q-item
              tag="label"
              data-testid="viewer-3d-stats-toggle"
            >
              <q-item-section>{{ t('viewDetail.showStats') }}</q-item-section>
              <q-item-section side>
                <q-toggle
                  v-model="showStats"
                  dense
                  data-view-ok
                />
              </q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
      </div>
      <div class="q-mb-sm text-caption text-grey-6">
        <template v-if="picking">
          <span
            class="text-amber-7"
            data-testid="viewer-3d-picking"
          >{{ t('aimAt.tapHint') }}</span>
          <q-btn
            flat
            dense
            no-caps
            color="primary"
            :label="t('app.actions.cancel')"
            @click="picking = null"
          />
        </template>
        <template v-else-if="through">
          {{ t('optics.throughHint', { name: throughView?.name || '' }) }}
          <q-btn
            flat
            dense
            no-caps
            color="primary"
            icon="3d_rotation"
            :label="t('optics.backToOrbit')"
            data-testid="viewer-3d-orbit"
            @click="through = null"
          />
        </template>
        <template v-else>
          {{ t(saveDevice && results.length ? 'placement.view3dHintAim' : 'placement.view3dHint') }}
        </template>
      </div>
      <div
        v-if="lightOn"
        class="q-mb-sm text-caption"
        :data-testid="look ? 'viewer-3d-look-status' : 'viewer-3d-live-status'"
      >
        <template v-if="look">
          <span class="text-amber-6">{{ t('looks.summary', { name: look.name, n: lit.length }) }}</span>
          <span class="text-grey-6"> · {{ t('looks.noDmx') }}</span>
          <q-btn
            flat
            dense
            no-caps
            size="sm"
            icon="lightbulb_outline"
            color="primary"
            :label="t('looks.off')"
            data-view-ok
            data-testid="viewer-3d-look-off"
            @click="lookOff"
          />
        </template>
        <template v-else-if="recorder.playing.value">
          <span
            class="text-amber-6"
            data-testid="viewer-3d-playing"
          >{{ t('dmxRecord.playing', { name: recorder.playing.value.name, at: clock(recorder.playedMs.value), of: clock(recorder.playing.value.duration) }) }}</span>
          <span class="text-grey-6"> · {{ t('looks.noDmx') }}</span>
          <q-btn
            flat
            dense
            no-caps
            size="sm"
            icon="stop"
            color="primary"
            :label="t('dmxRecord.stop')"
            data-view-ok
            data-testid="viewer-3d-play-stop"
            @click="stopPlayback"
          />
        </template>
        <template v-else>
          <span class="text-amber-6">{{ liveSummary }}</span>
          <span
            v-for="(note, i) in liveNotes"
            :key="i"
            class="text-grey-6"
          > · {{ note }}</span>
          <q-btn
            v-if="live.on.value && auth.canEdit && live.dark.value.noLayout.length"
            flat
            dense
            no-caps
            size="sm"
            icon="library_books"
            color="primary"
            :label="t('liveLight.openLibrary')"
            data-edit
            data-testid="viewer-3d-live-library"
            @click="openLibrary"
          />
          <q-btn
            v-if="live.on.value && auth.canEdit"
            flat
            dense
            no-caps
            size="sm"
            :icon="recorder.recording.value ? 'stop' : 'fiber_manual_record'"
            :color="recorder.recording.value ? 'negative' : 'red-5'"
            :label="recorder.recording.value ? t('dmxRecord.stopRecording', { at: clock(recorder.recordedMs.value) }) : t('dmxRecord.record')"
            data-edit
            data-testid="viewer-3d-record"
            @click="toggleRecording"
          />
        </template>
        <span class="inline-block q-ml-md text-grey-6 haze">
          {{ t('liveLight.haze') }}
          <q-slider
            v-model="haze"
            class="inline-block q-ml-sm"
            style="width: 120px; vertical-align: middle"
            :min="0"
            :max="1"
            :step="0.05"
            dense
            color="amber"
            data-view-ok
            data-testid="viewer-3d-haze"
          />
        </span>
        <q-toggle
          v-model="shadows"
          dense
          size="sm"
          color="amber"
          class="q-ml-md text-grey-6"
          :label="t('liveLight.shadows')"
          data-view-ok
          data-testid="viewer-3d-shadows"
        />
      </div>
      <!-- On a phone the side panel (views list, or the aim panel) goes under the scene. -->
      <div
        class="col no-wrap"
        :class="$q.screen.lt.sm ? 'column' : 'row'"
      >
        <!-- The data-* attributes say what was built, for tests and for anyone checking a scene
             without WebGL: how many surfaces, walls and objects, and whether WebGL came up. -->
        <div
          ref="host"
          class="col viewer-host"
          data-testid="viewer-3d"
          :data-webgl="webgl"
          :data-surfaces="counts.surfaces"
          :data-objects="counts.objects"
          :data-walls="counts.walls"
          :data-rigging="counts.rigging"
          :data-people="counts.people"
          :data-performers="counts.performers"
          :data-singers="counts.singers"
          :data-frame-ms="stats.frameMs"
          :data-pixel-ratio="stats.pixelRatio"
          :data-update-rate="stats.rate"
          :data-draw-calls="stats.drawCalls"
          :data-detail="detail"
          :data-shadow-casters="stats.casters"
          :data-instanced="stats.instanced"
          :data-models="counts.models"
          :data-live="counts.live"
          :data-live-lit="counts.liveLit"
          :data-through="through || ''"
          :data-camera="cameraView"
          :data-guides="lightOn ? 'hidden' : 'shown'"
          @pointerdown="onPointerDown"
          @pointerup="onPointerUp"
        >
          <div
            v-if="webgl === 'false'"
            class="absolute-center text-grey-5"
          >
            {{ t('placement.noWebgl') }}
          </div>
          <div
            v-if="showStats && webgl === 'true'"
            class="viewer-stats"
            data-testid="viewer-3d-stats"
          >
            {{ statsLine }}
          </div>
        </div>
        <div
          v-if="results.length || aimView || (look && lookPanel)"
          class="views-panel"
          :class="$q.screen.lt.sm ? 'views-panel--below' : 'views-panel--side'"
          :style="sheetDrag ? { transform: `translateY(${sheetDrag}px)`, transition: 'none' } : null"
        >
          <!-- On a phone the looks and aim panels are a sheet under the scene: swipe the bar down
               to close it (the look stays on). -->
          <div
            v-if="$q.screen.lt.sm && (aimView || (look && lookPanel))"
            class="sheet-handle"
            data-view-ok
            data-testid="viewer-3d-sheet-handle"
            @pointerdown="sheetStart"
            @pointermove="sheetMove"
            @pointerup="sheetEnd"
            @pointercancel="sheetEnd"
          >
            <div class="sheet-handle__bar" />
          </div>
          <LookPanel
            v-if="look && lookPanel && !aimView"
            v-model="look"
            :kinds="lookKinds"
            :saved="savedLooks"
            :can-edit="auth.canEdit"
            :picking="picking?.group === 'moving_head'"
            @pick-heads="startPick({ group: 'moving_head' })"
            @save="saveLook"
            @delete="deleteLook"
            @close="lookPanel = false"
          />
          <AimPanel
            v-else-if="aimView && aimDevice"
            :view="aimView"
            :device="aimDevice"
            :readonly="!saveDevice"
            :picking="picking?.id === aimView.id"
            :head-aim="headAims[aimView.id] || null"
            @pick="startPick({ id: aimView.id })"
            @preview="(c) => mergeDraft(aimView.id, c)"
            @commit="commitAim"
            @close="aiming = null"
          />
          <q-list
            v-else
            dense
            separator
            data-testid="viewer-3d-views"
          >
            <q-item-label header>
              {{ t('optics.views') }}
            </q-item-label>
            <q-item
              v-for="r in results"
              :key="r.id"
              data-testid="view-row"
              :data-name="r.name"
              :data-kind="r.kind"
              :data-target="r.target || ''"
              :data-distance="r.distanceM == null ? '' : r.distanceM.toFixed(2)"
              :data-status="r.status || ''"
              :data-spill="r.spill ? 'true' : ''"
              :data-keystone-v="r.keystone ? Math.abs(r.keystone.v).toFixed(1) : ''"
              :data-keystone-h="r.keystone ? Math.abs(r.keystone.h).toFixed(1) : ''"
              :data-kept="r.keystone ? r.keystone.keptPct.toFixed(0) : ''"
            >
              <q-item-section>
                <q-item-label class="row items-center no-wrap">
                  <q-icon
                    :name="r.kind === 'camera' ? 'videocam' : 'slideshow'"
                    :color="r.kind === 'camera' ? 'light-blue-4' : 'purple-3'"
                    class="q-mr-sm"
                  />
                  <span class="ellipsis">{{ r.name }}</span>
                </q-item-label>
                <!-- what is missing before a view can be drawn, instead of drawing nothing -->
                <q-item-label
                  v-if="r.missing.length"
                  caption
                  class="text-warning"
                  data-testid="view-missing"
                >
                  {{ r.linked ? t(`optics.missing.${r.kind}`, { fields: r.missing.map((f) => t(`optics.field.${f}`)).join(', ') }) : t(`optics.unlinked.${r.kind}`) }}
                </q-item-label>
                <template v-else>
                  <q-item-label caption>
                    <template v-if="r.distanceM == null">
                      {{ t('optics.hitsNothing') }}
                    </template>
                    <template v-else>
                      {{ t('optics.hits', { target: targetLabel(r), m: r.distanceM.toFixed(1) }) }}
                    </template>
                  </q-item-label>
                  <q-item-label
                    v-if="r.sizeText"
                    caption
                  >
                    {{ r.sizeText }}
                  </q-item-label>
                  <q-item-label
                    v-if="r.keystoneText"
                    caption
                    data-testid="view-keystone"
                  >
                    {{ r.keystoneText }}
                  </q-item-label>
                  <q-item-label
                    v-for="(w, i) in r.warnings"
                    :key="i"
                    caption
                    class="text-warning"
                    data-testid="view-warning"
                  >
                    <q-icon
                      name="warning"
                      size="14px"
                    />
                    {{ w }}
                  </q-item-label>
                  <!-- labelled actions: an eye alone read as "hide the lines" -->
                  <div class="row items-center q-gutter-x-xs q-mt-xs">
                    <q-btn
                      dense
                      flat
                      no-caps
                      size="sm"
                      color="primary"
                      :icon="through === r.id ? 'close' : 'photo_camera_front'"
                      :label="through === r.id ? t('optics.stopLooking') : t('optics.lookThrough')"
                      data-testid="view-look-through"
                      @click="through = through === r.id ? null : r.id"
                    />
                    <q-btn
                      v-if="saveDevice"
                      dense
                      flat
                      no-caps
                      size="sm"
                      color="primary"
                      icon="tune"
                      :label="t('optics.aim.open')"
                      data-testid="view-aim"
                      @click="aiming = r.id"
                    />
                    <q-toggle
                      :model-value="!hiddenLines.has(r.id)"
                      dense
                      size="sm"
                      :label="t('optics.lines')"
                      data-testid="view-lines"
                      @update:model-value="(v) => toggleLines(r.id, v)"
                    />
                  </div>
                </template>
              </q-item-section>
            </q-item>
          </q-list>
        </div>
      </div>
    </div>
    <FixtureLibraryDialog
      v-if="jobId"
      v-model="libraryOpen"
      :job-id="jobId"
      :open-type="libraryType"
    />
  </AppDialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, toRef, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
// static: this whole component is a lazy chunk (defineAsyncComponent in the pages), so three.js
// is still only fetched when the 3D view is first opened
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { cameraFov, objectPose, projectorFov, riggingPose, sceneCentre, surfaceTriangles, viewRays, wallQuads } from '@/utils/scene3d';
import { RIGGING_STATUS_COLOR } from '@/utils/plotRigging';
import { keystoneOf } from '@/utils/keystone';
import { IMAGE_ASPECT, fillDistanceRangeM, fitStatus } from '@/utils/projection';
import { isPlotElement } from '@/utils/workspace';
import AppDialog from '@/components/AppDialog.vue';
import FixtureLibraryDialog from '@/components/FixtureLibraryDialog.vue';
import AimPanel from '@/components/AimPanel.vue';
import LookPanel from '@/components/LookPanel.vue';
import { BUILTIN_LOOKS, clearLegacyLooks, legacyLooks, lookState } from '@/utils/simpleLooks';
import { useLightingLooksStore } from '@/stores/lightingLooks';
import { useAuthStore } from '@/stores/auth';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { api } from '@/boot/api';
import { paintedModel, plotModelFor } from '@/utils/plotModels';
import { createModelLibrary } from '@/utils/modelLibrary';
import { useLiveLight } from '@/composables/useLiveLight';
import { useDmxRecorder } from '@/composables/useDmxRecorder';
import { STALE_MS, aimFixedFrom, aimHead, beamDirection, fixtureShapeOf, fixtureState, freshLevels, hasLayout } from '@/utils/fixtureVisual';
import { cellOrigins, fixtureBody, headCentre, lightLenses, turnHead } from '@/utils/liveShapes';
import { createLiveLight } from '@/utils/liveLight3d';
import { gdtfBody } from '@/utils/gdtfModel';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import { sizeZOf } from '@/utils/placement';
import { SIMPLE_PART_M, lookOf, mergeByMaterial, performerFigure, roleOf, setFigureName } from '@/utils/performerFigure';
import { usePerformerMics } from '@/composables/usePerformerMics';
import { choirLook, choirRisers, choirSize, choirSpots } from '@/utils/choir';
import { DETAIL, DETAILS, askRate, frameAverage, maxPixelRatio, nextDetail, nextPixelRatio, startDetail } from '@/utils/frameRate';
import { instanceAlike } from '@/utils/instanceAlike';
import { CAMERA_PRESETS, cameraPreset, fitWidth, snapshotName, stageBox, standInSpots } from '@/utils/cameraPresets';

// A 3D view of the venue and everything placed in it (#269, phase 4): floors, roofs, walls derived
// from the venue outline (a toggle; nothing stored), and each object as a box of its real size at
// its elevation, turned by yaw / pitch / roll, with an arrow out of its front.
//
// Gear linked to a Stockwire product is drawn as the product's Stockwire 3D model instead (#418,
// a toggle): one of Stockwire's built-in models at the item's size, or an uploaded .glb, as the
// API resolves them (/stockwire/product-models). Everything else with a known look on the plan, such
// as a drum kit or a wedge, gets the built-in model that fits it (utils/plotModels.js). The box stays as an invisible stand-in, so
// picking, the projector hit test and "look through" work on the item's real size either way.
//
// Cameras and projectors (`views`, from utils/opticalViews.js) also get their frustum cast at the
// room: the outline of where the picture lands on floors, walls, roofs and other objects (a
// screen, say), the distance, the frame / image size, and for a projector: whether its zoom can
// fit the screen it hits, whether the image spills onto more than one surface (or past
// everything), and the keystone it needs on the surface it lands on, against what it can correct
// (utils/keystone.js). Any of them can be looked through, and aimed from here (AimPanel): its
// sliders preview live (a local draft over the devices) and save through `saveDevice` on release,
// so the edit is the same realtime graph edit as on the plan. Without `saveDevice` it is read
// only. Built when opened, torn down when closed (no WebGL context kept), rebuilt on changes.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  surfaces: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  frame: { type: Object, default: null },
  deviceScale: { type: Number, default: 1 },
  views: { type: Array, default: () => [] },
  // the venue's stored "has walls" (false = open air): where the walls toggle starts
  hasWalls: { type: Boolean, default: true },
  // (deviceId, changes) => Promise: saves an aim edit; null = read only
  saveDevice: { type: Function, default: null },
  // trusses and hang points drawn on the plot (#383): utils/plotRigging.js riggingOverlay's
  // shapes (stage cm, trim, capacity status); hung at their trim height, in the status colour
  rigging: { type: Array, default: () => [] },
  // The job, for live light (Link's live DMX drawn on the fixtures); null on a venue's base rig.
  jobId: { type: String, default: null },
  // the job's or venue's name, for the file name of a saved picture
  title: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();
const $q = useQuasar();

const host = ref(null);
const webgl = ref('');
const showRoofs = ref(true);
// Walls are a guess from the outline (an open-air site has none), so hiding them also takes them
// out of the hit test: a projector then throws past where a wall would be.
const showWalls = ref(props.hasWalls);
// The page can open this before its venue has loaded (has-walls is then the default true); follow
// the real value when it arrives, and when someone changes it, so an open-air site starts with no walls.
watch(
  () => props.hasWalls,
  (v) => (showWalls.value = v),
);
const through = ref(null); // the id of the view being looked through, or null = orbit
const aiming = ref(null); // the id of the view in the aim panel
const hiddenLines = ref(new Set());
// what the device tuning chose, on the view for tests and support (data-frame-ms etc.)
const stats = reactive({ frameMs: 0, pixelRatio: 0, rate: 10, drawCalls: 0, casters: 0, instanced: 0 });
// How much the view draws (utils/frameRate.js DETAIL): 'auto' follows the device and the rig, or
// one level picked here. Kept per browser, like Shadows: it is about this machine, not the job.
const detailChoice = ref(localStorage.getItem('sw.viewDetail') || 'auto');
const autoDetail = ref('high');
const detail = computed(() => (DETAILS.includes(detailChoice.value) ? detailChoice.value : autoDetail.value));
let wentDown = false; // auto has had to go down once this session: it does not climb back
watch(detailChoice, (v) => {
  localStorage.setItem('sw.viewDetail', v);
  wentDown = false;
});
watch(detail, () => applyDetail());
// the small frame-rate and detail readout over the scene (per browser, off by default)
const showStats = ref(localStorage.getItem('sw.viewStats') === 'true');
watch(showStats, (v) => localStorage.setItem('sw.viewStats', String(v)));
const statsLine = computed(() =>
  [
    stats.frameMs ? t('viewDetail.fps', { n: Math.round(1000 / stats.frameMs) }) : t('viewDetail.fpsIdle'),
    t('viewDetail.level', { level: t(`viewDetail.${detail.value}`) }),
    t('viewDetail.updates', { n: stats.rate }),
    t('viewDetail.pixels', { n: stats.pixelRatio }),
    t('viewDetail.draws', { n: stats.drawCalls }),
  ].join(' · '),
);
const counts = reactive({ surfaces: 0, objects: 0, walls: 0, rigging: 0, models: 0, live: 0, liveLit: 0, people: 0, performers: 0, singers: 0 });
// Stockwire product id -> its model (null = a box), from the API; only asked for ids not yet known.
const models = ref({});
const modelsAvailable = ref(false); // Stockwire is connected: show the toggle
// something on the plan has a built-in model of its own: show it without Stockwire too
const plotModelsAvailable = computed(() => effective.value.some((d) => plotModelFor(d)));
const showModels = ref(true);
const results = ref([]);
const throughView = computed(() => results.value.find((r) => r.id === through.value) || null);
// A camera or projector (a cast view with its lens), or a lit fixture: aimed with the same panel,
// placement only (yaw, pitch, roll, elevation), so its beam can be pointed from here.
const aimView = computed(
  () =>
    results.value.find((r) => r.id === aiming.value && r.lens) ||
    fixtureAim(aiming.value) ||
    null,
);

// Unsaved slider values by device id: placement columns at the top, attributes nested, as the
// PATCH body. Merged over the devices for the scene, dropped once the save is back.
const drafts = reactive({});
// A load hung on a truss or point with a trim, with no elevation of its own, is drawn hanging
// under it (its top 15 cm under the trim, half a 30 cm truss) rather than on the floor: view only,
// nothing is saved. An elevation set on the item always wins.
const trims = computed(() => new Map(props.rigging.filter((r) => Number(r.trimCm) > 0).map((r) => [r.id, Number(r.trimCm)])));
function hungDefault(d) {
  const trim = d.canvas_elevation_cm == null ? trims.value.get(d.attributes?.rigging_point_id) : null;
  return trim ? { ...d, canvas_elevation_cm: Math.max(0, trim - 15 - sizeZOf(d)) } : d;
}
const effective = computed(() =>
  props.devices.map((d) => {
    const draft = drafts[d.id];
    return hungDefault(draft ? { ...d, ...draft, attributes: { ...(d.attributes || {}), ...(draft.attributes || {}) } } : d);
  }),
);
const aimDevice = computed(() => effective.value.find((d) => d.id === aiming.value) || null);

// --- live light ---------------------------------------------------------------------------------
// The job's linked Link listens to Art-Net/sACN on the fixtures' universes (useLiveLight) and the
// beams follow what it hears (utils/liveLight3d.js). A universe not heard for STALE_MS is drawn dark.
// Link sends only changes, and the whole universe every 5 s (lighting_monitor KEYFRAME_SECONDS), so
// a look that holds still sends nothing for up to 5 s: the limit must be longer than that. A console
// that stops sending is caught by Link itself, which then reports no source and zero levels.
// (STALE_MS and freshLevels live in utils/fixtureVisual.js.)
const live = useLiveLight(toRef(props, 'jobId'), effective);
// A performer tied to a mic plan person carries the mic they hold in the running song over their
// head ("Anna · Mic 3"); a new song only swaps the name tags, the scene is not rebuilt.
const performerMics = usePerformerMics(toRef(props, 'jobId'), toRef(props, 'devices'));
const figureName = (d) => performerMics.value.get(d.id) || d.attributes?.label || '';
watch(performerMics, () => {
  if (!ctx?.figures?.size) return;
  for (const { figure, device } of ctx.figures.values()) setFigureName(three, figure, figureName(device));
  render();
});
const nowTick = ref(Date.now());
// how much of each beam shows in the air (0 clean air .. 1 thick haze); kept per browser
const storedHaze = Number(localStorage.getItem('sw.liveHaze'));
const haze = ref(localStorage.getItem('sw.liveHaze') != null && Number.isFinite(storedHaze) ? Math.min(1, Math.max(0, storedHaze)) : 0.6);
watch(haze, (v) => {
  localStorage.setItem('sw.liveHaze', String(v));
  ctx?.live.setHaze(v);
});
// shadows from the brightest beams (gear in a beam shades the floor behind it); kept per browser,
// as a slow laptop may want them off
// performers and choirs placed on the plot (drawn as people); with none, "People" puts stand-ins on
// the stage
const placedPerformers = computed(
  () =>
    effective.value.filter((d) => isPlotElement(d) && ['performer', 'choir'].includes(d.attributes?.element_type))
      .length,
);
// stand-in people on the stage, to judge face light (per browser, off by default)
const people = ref(localStorage.getItem('sw.standIns') === 'true');
watch(people, (v) => {
  localStorage.setItem('sw.standIns', String(v));
  scheduleBuild();
});
const shadows = ref(localStorage.getItem('sw.liveShadows') !== 'false');
watch(shadows, (v) => {
  localStorage.setItem('sw.liveShadows', String(v));
  ctx?.live.setShadows(v);
  stats.casters = ctx?.live.casting() || 0;
  render();
});
// --- simple looks: the rig lit from a look set here (utils/simpleLooks.js), with no desk or Link;
// only this view changes. Every patched fixture is drawn, a mode with no 3D layout as a par.
const look = ref(null);
// the looks panel is open (a look can stay on with the panel closed)
const lookPanel = ref(false);
const looksStore = useLightingLooksStore();
const auth = useAuthStore();
const libraryOpen = ref(false); // to give the dark fixtures of the live light a layout
// saved on the job, shared with the crew (stores/lightingLooks.js)
const savedLooks = computed(() => (props.jobId ? looksStore.looksFor(props.jobId) : []));
async function loadJobLooks() {
  if (!props.jobId) return;
  await looksStore.load(props.jobId).catch(() => {});
  // looks this browser kept before they were saved on the job: an editor moves them over once
  const old = legacyLooks(props.jobId);
  if (old.length && auth.canEdit) {
    for (const l of old) if (!savedLooks.value.some((s) => s.name === l.name)) await looksStore.saveLook(props.jobId, { ...l, id: null });
    if (!looksStore.error) clearLegacyLooks(props.jobId);
  }
}
const recorder = useDmxRecorder(toRef(props, 'jobId'), () => live.frames(), live.watched);
const recordings = computed(() => (props.jobId ? looksStore.recordingsFor(props.jobId) : []));
const lightOn = computed(() => live.on.value || !!look.value || recorder.isPlaying.value);
// the fixtures the light layer draws now
const lit = computed(() => (look.value ? live.fixtures.value : live.drawable.value));
const lookKinds = computed(() => [...new Set(live.fixtures.value.map((f) => fixtureShapeOf(f.visual)))]);
const clock = (ms) => {
  const s = Math.round((Number(ms) || 0) / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};
// --- DMX recordings: record what the Link hears, play it back with no desk (useDmxRecorder) ---
async function toggleRecording() {
  if (!recorder.recording.value) {
    recorder.startRecording();
    return;
  }
  const frames = recorder.stopRecording();
  if (!frames.length) {
    $q.notify({ type: 'warning', message: t('dmxRecord.nothing') });
    return;
  }
  const now = new Date();
  $q.dialog({
    title: t('dmxRecord.saveTitle'),
    prompt: { model: t('dmxRecord.defaultName', { time: now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }), type: 'text' },
    cancel: true,
  }).onOk(async (name) => {
    const saved = await recorder.save(String(name || '').trim().slice(0, 80) || t('dmxRecord.title'), frames);
    if (!saved) $q.notify({ type: 'negative', message: looksStore.error });
  });
}
watch(recorder.full, (v) => v && void toggleRecording());
async function playRecording(meta) {
  if (recorder.playing.value?.id === meta.id) return stopPlayback();
  look.value = null;
  if (live.on.value) live.stop();
  aiming.value = null;
  try {
    await recorder.play(meta);
  } catch (err) {
    $q.notify({ type: 'negative', message: String(err?.message || err) });
    return;
  }
  applyLive();
  scheduleBuild();
}
function stopPlayback() {
  recorder.stopPlayback();
  applyLive();
  scheduleBuild();
}
function deleteRecording(meta) {
  $q.dialog({ title: t('dmxRecord.deleteTitle'), message: t('dmxRecord.deleteMessage', { name: meta.name }), cancel: true }).onOk(async () => {
    if (recorder.playing.value?.id === meta.id) stopPlayback();
    await looksStore.deleteRecording(props.jobId, meta.id);
    if (looksStore.error) $q.notify({ type: 'negative', message: looksStore.error });
  });
}

// The Looks button opens the panel, starting a look when none is on. Closing the panel keeps the
// look on, so it can be seen with the whole width; "Lights off" in the status line ends it.
function toggleLooks() {
  if (look.value) {
    lookPanel.value = !lookPanel.value;
    return;
  }
  lookPanel.value = true;
  if (recorder.playing.value) recorder.stopPlayback();
  void loadJobLooks();
  if (live.on.value) live.stop();
  look.value = { ...JSON.parse(JSON.stringify(savedLooks.value[0] || BUILTIN_LOOKS[0])), name: savedLooks.value[0]?.name || t(`looks.builtin.${BUILTIN_LOOKS[0].id}`) };
  aiming.value = null;
  applyLive();
  scheduleBuild();
}
// Swiping the phone sheet's bar down: it follows the finger, and past SHEET_CLOSE_PX it closes the
// aim panel, or else the looks panel. A short drag springs back.
const SHEET_CLOSE_PX = 60;
const sheetDrag = ref(0);
let sheetFrom = null;
function sheetStart(e) {
  sheetFrom = e.clientY;
  e.currentTarget.setPointerCapture?.(e.pointerId);
}
function sheetMove(e) {
  if (sheetFrom == null) return;
  sheetDrag.value = Math.max(0, e.clientY - sheetFrom);
}
function sheetEnd() {
  if (sheetFrom == null) return;
  const far = sheetDrag.value > SHEET_CLOSE_PX;
  sheetFrom = null;
  sheetDrag.value = 0;
  if (!far) return;
  if (aimView.value) aiming.value = null;
  else lookPanel.value = false;
}
function lookOff() {
  look.value = null;
  lookPanel.value = false;
  applyLive();
  scheduleBuild();
}
async function saveLook(name) {
  // saving under the name of a saved look replaces it (the server drops the old one)
  const same = savedLooks.value.find((l) => l.name === name);
  const saved = await looksStore.saveLook(props.jobId, { ...JSON.parse(JSON.stringify(look.value)), id: same?.id || null, name });
  if (saved) look.value = saved;
  else $q.notify({ type: 'negative', message: looksStore.error });
}
async function deleteLook(id) {
  await looksStore.deleteLook(props.jobId, id);
  if (looksStore.error) $q.notify({ type: 'negative', message: looksStore.error });
}
const liveIds = computed(() => new Set(lit.value.map((f) => f.device.id)));

// --- aiming by a tap: pick a fixture (the aim panel) or the look's heads, then tap the spot ---
// picking: { id } for one fixture, { group: 'moving_head' } for every head of the look
const picking = ref(null);
// device id -> the last aimHead result for a moving head, shown in the aim panel
const headAims = reactive({});
function startPick(what) {
  picking.value = picking.value && JSON.stringify(picking.value) === JSON.stringify(what) ? null : what;
}
// A moving head's head centre (world) and the world -> its own axes turn, for aiming.
function headFrame(id) {
  const group = ctx?.groups.get(id);
  const pose = ctx?.poses?.get(id);
  if (!group || !pose) return null;
  const { Quaternion, Vector3 } = three;
  const hung = pose.bottomCm - pose.floorCm >= 100;
  const centre = group.localToWorld(new Vector3(0, headCentre(pose.size[1], hung), 0));
  const inverse = group.getWorldQuaternion(new Quaternion()).invert();
  return { centre, inverse, hung };
}
// pan/tilt that point a head at `point` (world, a three Vector3 or [x, y, z])
function headAimAt(id, point, visual) {
  const frame = headFrame(id);
  if (!frame) return null;
  const { Vector3 } = three;
  const local = new Vector3(...(Array.isArray(point) ? point : point.toArray())).sub(frame.centre).applyQuaternion(frame.inverse);
  return aimHead(local.toArray(), frame.hung, visual);
}
function onPick(point) {
  const what = picking.value;
  picking.value = null;
  if (what.group) {
    // every head of the look at this spot
    const g = look.value?.groups?.moving_head;
    if (g) look.value = { ...look.value, id: 'custom', name: t('looks.custom'), groups: { ...look.value.groups, moving_head: { ...g, position: 'point', point: point.toArray() } } };
    return;
  }
  const fixture = lit.value.find((f) => f.device.id === what.id);
  if (!fixture) return;
  if (fixtureShapeOf(fixture.visual) === 'moving_head') {
    const result = headAimAt(what.id, point, fixture.visual);
    if (!result) return;
    headAims[what.id] = result;
    // in a look the head points there in this view (the desk does it in live light)
    if (look.value) look.value = { ...look.value, focus: { ...(look.value.focus || {}), [what.id]: point.toArray() } };
    return;
  }
  // a fixed fixture: turn it so its front points at the spot, saved like the aim sliders
  if (!props.saveDevice) return;
  const group = ctx.groups.get(what.id);
  const pose = ctx.poses.get(what.id);
  const centre = group.getWorldPosition(new three.Vector3()).toArray();
  // the beam leaves the front face, not the centre (aimFixedFrom)
  const { yaw, pitch } = aimFixedFrom(three, centre, pose.size[2], point.toArray(), Number(aimDevice.value?.canvas_roll) || 0);
  commitAim({ canvas_rotation: Math.round(yaw * 10) / 10, canvas_pitch: Math.round(pitch * 10) / 10 });
}
// A tapped fixture: its name and patch, lit or not; while the rig is lit it can also be aimed.
function fixtureAim(id) {
  if (!id) return null;
  const patched = live.fixtures.value.find((f) => f.device.id === id);
  const aimable = lightOn.value && liveIds.value.has(id);
  if (!patched && !aimable) return null;
  const d = effective.value.find((x) => x.id === id);
  const pose = d && ctx?.poses?.get(id);
  if (!pose) return null;
  const fixture = lit.value.find((f) => f.device.id === id) || patched;
  const a = d.attributes || {};
  const footprint = Number(a.footprint) || 0;
  return {
    id,
    kind: 'fixture',
    infoOnly: !aimable,
    moving: fixtureShapeOf(fixture?.visual) === 'moving_head',
    name: a.label || d.name,
    type: [a.fixture_type, a.channel_mode].filter(Boolean).join(' · '),
    patch: patched
      ? {
          universe: patched.universe,
          address: patched.address,
          last: footprint > 1 ? patched.address + footprint - 1 : null,
        }
      : null,
    lens: {},
    elevationCm: Math.round(pose.bottomCm - pose.floorCm),
  };
}
const universeList = (list) => list.map((u) => `U${u}`).join(', ');
const libraryType = ref(null);
function openLibrary() {
  libraryType.value = live.fixtures.value.find((f) => f.typeId && !hasLayout(f.visual))?.typeId || null;
  libraryOpen.value = true;
}
const MOST_NAMED = 4; // types in one note of the status line
const fixtureList = (list) => {
  const named = list.slice(0, MOST_NAMED).map(({ name, count }) => `${count} × ${name}`);
  return [...named, ...(list.length > MOST_NAMED ? ['…'] : [])].join(', ');
};
const liveSummary = computed(() =>
  live.drawable.value.length
    ? t('liveLight.summary', { n: live.drawable.value.length, universes: universeList(live.watched.value) })
    : t('liveLight.nothing'),
);
const liveNotes = computed(() => {
  const notes = [];
  if (live.desk.value) notes.push(t('liveLight.desk', { name: live.desk.value.name }));
  else if (!live.utility.value) notes.push(t(live.linkedOld.value ? 'liveLight.oldLink' : 'liveLight.noLink'));
  if (live.error.value) notes.push(live.error.value);
  const { noLayout, noMode } = live.dark.value;
  if (noLayout.length) notes.push(t('liveLight.noLayout', { fixtures: fixtureList(noLayout) }));
  if (noMode.length) notes.push(t('liveLight.noMode', { fixtures: fixtureList(noMode) }));
  if (live.overCap.value.length) notes.push(t('liveLight.overCap', { universes: universeList(live.overCap.value) }));
  const frames = live.frames();
  const silent = live.watched.value.filter((u) => {
    const f = frames[u];
    return !f || nowTick.value - f.at > STALE_MS || !(f.sources || []).length;
  });
  if ((live.desk.value || live.utility.value) && silent.length) notes.push(t('liveLight.silent', { universes: universeList(silent) }));
  if (props.saveDevice && counts.live) notes.push(t('liveLight.tapToAim'));
  if (counts.live < live.drawable.value.length) {
    notes.push(t('liveLight.unplaced', { n: live.drawable.value.length - counts.live }));
  }
  return notes;
});

// What each drawn fixture shows now, as beams for the live layer (world axes): one per fixture, or
// one per pixel cell (ids "device#cell") for a fixture with cells. Also counts the fixtures placed.
let liveShown = new Map(); // beam id -> { colour } of its target, for lighting the drawn lenses
function liveTargets() {
  const { Quaternion, Vector3 } = three;
  const frames = recorder.playing.value ? recorder.frames() : live.frames();
  const now = Date.now();
  const v = new Vector3();
  const out = [];
  let placed = 0;
  // a look spreads its effects over each kind's fixtures in plot order (left to right)
  const kindOf = new Map(lit.value.map((f) => [f.device.id, fixtureShapeOf(f.visual)]));
  const order = {};
  if (look.value) {
    const byX = [...lit.value].sort((a, b) => (ctx.poses?.get(a.device.id)?.position[0] ?? 0) - (ctx.poses?.get(b.device.id)?.position[0] ?? 0));
    for (const f of byX) (order[kindOf.get(f.device.id)] ||= []).push(f.device.id);
  }
  for (const f of lit.value) {
    const group = ctx.groups.get(f.device.id);
    const pose = ctx.poses?.get(f.device.id);
    if (!group || !pose || !group.visible) continue;
    placed += 1;
    const kind = kindOf.get(f.device.id);
    const state = look.value
      ? lookState(look.value, kind, order[kind].indexOf(f.device.id), order[kind].length, {
          cells: f.visual?.cells?.length || 0,
          timeS: now / 1000,
          beamDeg: f.visual?.beam_deg,
        })
      : fixtureState(f.visual, freshLevels(frames[f.universe], now), f.address);
    // drawn as a moving head (its layout's shape says so) = aimed like one, even with no pan or
    // tilt channel: its beam then leaves the drawn head, at pan and tilt centre
    if (kind === 'moving_head') state.moving = true;
    // a moving head 1 m or more above its floor hangs, so it points down at pan/tilt centre
    const hung = pose.bottomCm - pose.floorCm >= 100;
    const [, h, depth] = pose.size;
    const q = group.getWorldQuaternion(new Quaternion());
    const common = { beamDeg: state.beamDeg, strobeHz: state.strobeHz, gobo: state.gobo };
    if (state.cells) {
      const origins = cellOrigins(pose.size, state.cells.length);
      const dir = v.set(0, 0, -1).applyQuaternion(q).toArray();
      state.cells.forEach((cell, i) => {
        const origin = group.localToWorld(new Vector3(...origins[i])).toArray();
        out.push({ ...common, id: `${f.device.id}#${i}`, origin, dir, intensity: cell.intensity, colour: cell.colour });
      });
      continue;
    }
    // the lens: a fixed fixture's front face; a moving head's head (utils/liveShapes.js)
    const local = state.moving ? [0, headCentre(h, hung), 0] : [0, 0, -depth / 2];
    const origin = group.localToWorld(v.set(...local)).toArray();
    const target = { ...common, id: f.device.id, origin, intensity: state.intensity, colour: state.colour };
    if (look.value && state.moving) {
      // a head aimed at a spot in this look (its own, or every head's)
      const spot = look.value.focus?.[f.device.id] || (look.value.groups?.moving_head?.position === 'point' && look.value.groups.moving_head.point);
      const aimed = spot && headAimAt(f.device.id, spot, f.visual);
      if (aimed) Object.assign(state, { pan: aimed.pan, tilt: aimed.tilt });
    }
    if (state.moving) {
      // pan and tilt are eased as angles, so the drawn head and the beam turn together
      const turned = new Vector3();
      target.pan = state.pan;
      target.tilt = state.tilt;
      target.aim = (pan, tilt) => turned.set(...beamDirection({ moving: true, pan, tilt }, hung)).applyQuaternion(q).toArray();
    } else {
      target.dir = v.set(...beamDirection(state, hung)).applyQuaternion(q).toArray();
    }
    out.push(target);
  }
  counts.live = placed;
  liveShown = new Map(out.map((t) => [t.id, t]));
  return out;
}

// Turn the drawn moving heads with their beams and light the drawn lenses in their colour.
function liveBodies() {
  // device id -> its beams' ids (one, or one per pixel cell "id#n")
  const beamsOf = new Map();
  for (const id of liveShown.keys()) {
    const device = id.split('#')[0];
    if (!beamsOf.has(device)) beamsOf.set(device, []);
    beamsOf.get(device).push(id);
  }
  for (const [id, parts] of ctx.bodies) {
    const pose = ctx.live.pose(id);
    if (pose) turnHead(parts, pose.pan, pose.tilt);
    lightLenses(
      parts,
      (beamsOf.get(id) || []).map((k) => ({ shown: ctx.live.shown(k), colour: liveShown.get(k).colour })),
    );
  }
}

let liveFrame = null;
let liveLast = 0;
// How long drawing takes on this device decides how smooth the live light is (utils/frameRate.js):
// every second of lit frames the view asks Link for as many DMX updates a second as it can draw,
// eases beams over one update, and draws fewer pixels when a frame takes too long.
const frameMs = frameAverage(30);
let tunedAt = 0;
let drewLast = false;
function tuneToDevice(now) {
  if (!frameMs.full || now - tunedAt < 1000) return;
  tunedAt = now;
  const ms = frameMs.value;
  live.setRate(askRate(ms));
  ctx.live.setUpdateRate(live.updateRate.value);
  const screen = window.devicePixelRatio || 1;
  const current = ctx.renderer.getPixelRatio();
  const ratio = nextPixelRatio(current, ms, screen, maxPixelRatio(detail.value, screen));
  if (ratio !== current) {
    setPixelRatio(ratio);
    frameMs.reset();
  } else if (detailChoice.value === 'auto') {
    // still too slow with the fewest pixels: draw less (no shadows, simpler people); plenty of
    // room with every pixel: draw more, until auto has once had to go down
    const next = nextDetail(autoDetail.value, { ratio, frameMs: ms, screen, wentDown });
    if (next !== autoDetail.value) {
      if (DETAILS.indexOf(next) < DETAILS.indexOf(autoDetail.value)) wentDown = true;
      autoDetail.value = next;
      frameMs.reset();
    }
  }
  stats.frameMs = Math.round(ms * 10) / 10;
  stats.drawCalls = ctx.renderer.info.render.calls;
  stats.pixelRatio = ctx.renderer.getPixelRatio();
  stats.rate = live.updateRate.value;
}

function setPixelRatio(ratio) {
  ctx.renderer.setPixelRatio(ratio);
  ctx.renderer.setSize(host.value.clientWidth, host.value.clientHeight);
  stats.pixelRatio = ratio;
}

// Put the detail level into effect: the beams' shadows and real lights at once, the pixel ratio
// down to what the level allows, and the scene rebuilt when people or surfaces are drawn differently.
function applyDetail() {
  if (!ctx) return;
  const level = DETAIL[detail.value];
  ctx.live.setDetail(level);
  stats.casters = ctx.live.casting();
  const screen = window.devicePixelRatio || 1;
  if (ctx.renderer.getPixelRatio() > maxPixelRatio(detail.value, screen)) setPixelRatio(maxPixelRatio(detail.value, screen));
  frameMs.reset();
  if (ctx.builtDetail && Object.entries(ctx.builtDetail).some(([part, drawn]) => drawn !== level[part])) scheduleBuild();
  else render();
}

// The level to start at: a guess from the device (its GPU, cores, memory, whether it is a phone)
// and the size of the rig and the crowd on it; the frame times correct it while it runs.
function guessDetail() {
  let gpu = '';
  try {
    const gl = ctx.renderer.getContext();
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    gpu = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER) || '');
  } catch {
    gpu = '';
  }
  let people = 0;
  for (const d of effective.value) {
    if (!isPlotElement(d)) continue;
    if (d.attributes?.element_type === 'performer') people += 1;
    if (d.attributes?.element_type === 'choir') people += choirSize(d).count;
  }
  return startDetail({
    gpu,
    cores: navigator.hardwareConcurrency || 8,
    memoryGb: navigator.deviceMemory || 8,
    phone: !!$q.platform.is.mobile,
    fixtures: live.fixtures.value.length,
    people,
  });
}

function liveTick(ts) {
  liveFrame = requestAnimationFrame(liveTick);
  if (!ctx?.live) return;
  const rawDt = liveLast ? ts - liveLast : 0;
  const dt = liveLast ? Math.min(0.25, rawDt / 1000) : 1 / 60;
  liveLast = ts;
  if (Date.now() - nowTick.value >= 1000) nowTick.value = Date.now();
  ctx.live.setTargets(liveTargets());
  counts.liveLit = ctx.live.litCount();
  // beams stop at the room (floors, risers, walls when shown, roofs when shown) and at gear and
  // people on the plot (their real size; a fixture's own body is skipped by the light layer)
  const landOn = ctx.targets.filter((m) => showRoofs.value || m.userData.surface !== 'roof');
  if (ctx.live.step(dt, landOn)) {
    liveBodies();
    render();
    // The time between two drawn frames, not how long render() ran: WebGL hands the work to the
    // GPU and returns, so a phone that is behind shows it as frames coming further apart.
    if (drewLast) frameMs.add(rawDt);
    drewLast = true;
  } else drewLast = false;
  tuneToDevice(ts);
}

// Dim the view's own lights while the rig is lit, so the beams read as light on a dark stage; the
// soft sky light keeps the room readable, and the floor grid fades.
function applyLive() {
  if (!ctx) return;
  const on = lightOn.value;
  ctx.ambient.intensity = on ? 0.35 : 1.1;
  ctx.sun.intensity = on ? 0.12 : 0.9;
  ctx.library.setReflections(on ? 0.2 : 1); // shiny gear mirrors a lit hall, which is dark now
  ctx.scene.background.setHex(on ? 0x080b10 : 0x10161b);
  ctx.grid.material.opacity = on ? 0.12 : 0.45;
  if (on && liveFrame == null) {
    liveLast = 0;
    liveFrame = requestAnimationFrame(liveTick);
  }
  if (!on) {
    if (liveFrame != null) cancelAnimationFrame(liveFrame);
    liveFrame = null;
    ctx.live.setTargets([]);
    counts.live = 0;
    counts.liveLit = 0;
    if (aiming.value && !results.value.some((r) => r.id === aiming.value)) aiming.value = null;
  }
  render();
}

async function setLive(on) {
  if (on) look.value = null;
  if (on && recorder.playing.value) recorder.stopPlayback();
  if (!on && recorder.recording.value) void toggleRecording();
  if (on) await live.start();
  else live.stop();
  applyLive();
  // fixtures are drawn as par cans and moving heads while live light is on
  scheduleBuild();
}

function mergeDraft(id, changes) {
  const current = drafts[id] || {};
  drafts[id] = { ...current, ...changes, attributes: { ...(current.attributes || {}), ...(changes.attributes || {}) } };
}
async function commitAim(changes) {
  const id = aiming.value;
  if (!id || !props.saveDevice) return;
  mergeDraft(id, changes);
  try {
    await props.saveDevice(id, changes);
  } finally {
    // the store now has the saved value (or the error was shown); the draft has done its job
    delete drafts[id];
  }
}
function toggleLines(id, shown) {
  const next = new Set(hiddenLines.value);
  if (shown) next.delete(id);
  else next.add(id);
  hiddenLines.value = next;
}

const DOMAIN_COLOUR = { audio: 0x3f873f, video: 0x26a69a, lighting: 0xffc107, power: 0xef5350 };
const ELEMENT_COLOUR = 0x42a5f5;
const VIEW_COLOUR = { camera: 0x4fc3f7, projector: 0xce93d8 };
const KEYSTONE_COLOUR = 0xfff176;
const MAX_THROW_M = 100; // a ray that hits nothing is drawn this far
const PER_EDGE = 10; // rays per side of the frame for the outline of where it lands
const KEYSTONE_NOTICE_DEG = 0.5; // below this a keystone is noise, not a correction

const three = THREE;
let ctx = null; // { renderer, scene, camera, controls, content, roofs, walls, views, targets, groups, observer }

const num = (v) => (v == null || v === '' || Number.isNaN(Number(v)) ? null : Number(v));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function targetLabel(r) {
  return r.targetName || t(`optics.surface.${r.target}`);
}

function render() {
  if (!ctx) return;
  const { renderer, scene } = ctx;
  const el = host.value;
  const w = el.clientWidth;
  const h = el.clientHeight;
  const view = ctx.throughCamera;
  if (!view) {
    renderer.setScissorTest(false);
    renderer.setViewport(0, 0, w, h);
    renderer.render(scene, ctx.camera);
    return;
  }
  // Looking through: the frame at the view's own aspect, letterboxed in the host, so what is
  // inside the box is exactly what the camera frames or the projector lights.
  const fit = Math.min(w / view.userData.aspect, h);
  const vw = Math.round(fit * view.userData.aspect);
  const vh = Math.round(fit);
  const x = Math.round((w - vw) / 2);
  const y = Math.round((h - vh) / 2);
  renderer.setScissorTest(false);
  renderer.setClearColor(0x000000);
  renderer.clear();
  renderer.setScissorTest(true);
  renderer.setViewport(x, y, vw, vh);
  renderer.setScissor(x, y, vw, vh);
  renderer.render(scene, view);
}

// the same size apart from rounding errors: items that share it draw alike
const sizeKey = ({ w, h, d }) => [w, h, d].map((n) => Math.round(n * 100) / 100).join('x');

function disposeGroup(group) {
  group.traverse((obj) => {
    if (obj.isInstancedMesh) obj.dispose(); // its own instance buffers; the pieces are shared
    // models from the library are shared between items and rebuilds; it disposes them on close
    if (obj.userData.shared) return;
    obj.geometry?.dispose();
    if (obj.material) [].concat(obj.material).forEach((m) => m.dispose());
  });
  group.clear();
}

function meshOf(positions, indices, material) {
  const { BufferGeometry, Float32BufferAttribute, Mesh } = three;
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return new Mesh(geometry, material);
}

// The drop lines and front arrows that help place gear: hidden while the rig is lit, where they
// would read as beams and clutter the picture.
function guide(object) {
  object.userData.guide = true;
  object.visible = !lightOn.value;
  ctx.guides.push(object);
  return object;
}
function showGuides() {
  for (const g of ctx?.guides || []) g.visible = !lightOn.value;
  render();
}

function lineOf(points, colour, loop = false) {
  const { BufferGeometry, Float32BufferAttribute, Line, LineLoop, LineBasicMaterial } = three;
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(points.flat(), 3));
  const Kind = loop ? LineLoop : Line;
  return new Kind(geometry, new LineBasicMaterial({ color: colour }));
}

// A patched fixture with no model of its own is drawn as its shape instead of a box, lit or dark
// (light off, or a fixture with no layout), so the rig reads as a rig: the shared par can (utils/modelLibrary.js), or a moving head whose yoke and
// head turn with pan and tilt, a bar with a lens per pixel cell, or a strobe (utils/liveShapes.js).
// A hung moving head is drawn upside down, base up, as it hangs from a truss.
function fixtureShape(d, pose, sizeCm) {
  const fixture = live.fixtures.value.find((f) => f.device.id === d.id);
  if (!fixture) return null;
  const hung = pose.bottomCm - pose.floorCm >= 100;
  // the GDTF's own 3D model, once loaded (until then, and without one, the shapes below)
  const gdtf = showModels.value ? gdtfModelFor(fixture.typeId) : null;
  if (gdtf) {
    const parts = gdtfBody(three, gdtf.model, gdtf.meshes, pose.size, { hung });
    ctx.bodies.set(d.id, parts);
    return parts.root;
  }
  const kind = fixtureShapeOf(fixture.visual);
  if (kind === 'par') {
    const par = ctx.library.objectFor({ base: 'par_light', turn: 0 }, sizeCm);
    if (par) ctx.alike?.push({ id: d.id, key: `par|${sizeKey(sizeCm)}`, object: par });
    return par;
  }
  const parts = fixtureBody(three, kind, pose.size, {
    hung,
    cells: fixture.visual?.cells?.length || 0,
  });
  ctx.bodies.set(d.id, parts);
  return parts.root;
}

// --- fixture bodies from the GDTF's own 3D model (utils/gdtfModel.js) -------------------------
// type id -> { model, meshes } once loaded, null while loading or when there is none
const gdtfModels = new Map();
const fixtureLibrary = useFixtureLibraryStore();
const hasGdtfModel = (f) => !!f.typeId && fixtureLibrary.types.some((x) => x.id === f.typeId && x.has_model);
// a patched fixture has its GDTF's model: the Models toggle shows, Stockwire or not
const gdtfAvailable = computed(() => live.fixtures.value.some(hasGdtfModel));
function gdtfModelFor(typeId) {
  if (!typeId || !props.jobId) return null;
  if (gdtfModels.has(typeId)) return gdtfModels.get(typeId);
  const type = fixtureLibrary.types.find((x) => x.id === typeId);
  if (!type?.has_model) return null;
  gdtfModels.set(typeId, null);
  void loadGdtfModel(typeId);
  return null;
}
async function loadGdtfModel(typeId) {
  try {
    const [{ data }, { GLTFLoader }] = await Promise.all([
      api.get(`/jobs/${props.jobId}/fixture-types/${typeId}/model`),
      import('three/examples/jsm/loaders/GLTFLoader.js'),
    ]);
    const loader = new GLTFLoader();
    const meshes = {};
    for (const [name, b64] of Object.entries(data.files || {})) {
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      try {
        meshes[name] = (await loader.parseAsync(bytes.buffer, '')).scene;
      } catch {
        // a mesh that doesn't load leaves that part out; its children still have their place
      }
    }
    if (!ctx) return;
    gdtfModels.set(typeId, Object.keys(meshes).length ? { model: data, meshes } : null);
    scheduleBuild();
  } catch {
    // no model (or the API is down): the drawn shape stays
  }
}
function disposeGdtfModels() {
  for (const entry of gdtfModels.values()) {
    for (const scene of Object.values(entry?.meshes || {})) {
      scene.traverse((o) => {
        o.geometry?.dispose();
        if (o.material) [].concat(o.material).forEach((m) => m.dispose());
      });
    }
  }
  gdtfModels.clear();
}

// Rebuilding on every slider tick would do the work many times per frame; once a frame is plenty.
let frameRequest = null;
function scheduleBuild() {
  if (frameRequest != null) return;
  frameRequest = requestAnimationFrame(() => {
    frameRequest = null;
    build();
  });
}

function build() {
  if (!ctx) return;
  const { Mesh, MeshStandardMaterial, BoxGeometry, ArrowHelper, Color, Vector3, DoubleSide, FrontSide, Group } = three;
  for (const g of [ctx.content, ctx.roofs, ctx.walls, ctx.views]) disposeGroup(g);
  ctx.targets = [];
  ctx.guides = [];
  ctx.groups = new Map();
  ctx.bodies = new Map();
  ctx.figures = new Map();
  ctx.choirs = 0;
  // people and surfaces are drawn at the detail level's own detail (utils/frameRate.js DETAIL); a change of
  // level rebuilds only when that differs from what this build drew
  const level = DETAIL[detail.value];
  ctx.builtDetail = { people: level.people, singers: level.singers, surfaces: level.surfaces };
  ctx.library.setSurfaces(level.surfaces);
  const figure = (role, options, kind) => {
    const simple = level[kind] === 'simple';
    return [performerFigure(three, role, { ...options, detail: simple ? 'simple' : 'full' }), simple ? SIMPLE_PART_M : 0];
  };
  // items whose bodies look exactly alike (pars of one size, the same Stockwire model), drawn
  // instanced after the loop (utils/instanceAlike.js)
  const alike = [];
  ctx.alike = alike;
  let surfaces = 0;
  for (const s of props.surfaces) {
    if (!s.polygon || s.polygon.length < 3) continue;
    const { positions, indices } = surfaceTriangles(s);
    const roof = s.kind === 'roof';
    const mesh = meshOf(
      positions,
      indices,
      new MeshStandardMaterial({
        color: roof ? 0x90a4ae : s.solid_below ? 0x7a5a4c : 0x76838a,
        transparent: roof,
        opacity: roof ? 0.3 : 1,
        side: DoubleSide,
        depthWrite: !roof,
      }),
    );
    mesh.userData = { surface: s.kind };
    mesh.receiveShadow = !roof;
    (roof ? ctx.roofs : ctx.content).add(mesh);
    ctx.targets.push(mesh);
    surfaces += 1;
  }
  const quads = wallQuads(props.frame, props.surfaces);
  if (quads.length) {
    // One mesh for all of them; front faces point into the room (wallQuads), and only those are
    // drawn (and hit), so the walls between an outside viewer and the room drop away as it orbits.
    const positions = quads.flat(2);
    const indices = quads.flatMap((_, i) => [4 * i, 4 * i + 1, 4 * i + 2, 4 * i, 4 * i + 2, 4 * i + 3]);
    const mesh = meshOf(positions, indices, new MeshStandardMaterial({ color: 0x8a99a2, side: FrontSide }));
    mesh.userData = { surface: 'wall' };
    mesh.receiveShadow = true;
    ctx.walls.add(mesh);
    if (showWalls.value) ctx.targets.push(mesh);
  }
  counts.walls = quads.length;
  let objects = 0;
  let models3d = 0;
  let performers = 0;
  const poses = new Map();
  const byId = new Map();
  for (const d of effective.value) {
    byId.set(d.id, d);
    const pose = objectPose(d, { frame: props.frame, surfaces: props.surfaces, deviceScale: props.deviceScale });
    if (!pose) continue;
    poses.set(d.id, pose);
    const group = new Group();
    group.position.set(...pose.position);
    group.rotation.set(...pose.rotation, pose.order);
    const colour = isPlotElement(d) ? ELEMENT_COLOUR : DOMAIN_COLOUR[d.domain] ?? 0x9e9e9e;
    const box = new Mesh(new BoxGeometry(...pose.size), new MeshStandardMaterial({ color: colour }));
    const sizeCm = { w: pose.size[0] * 100, h: pose.size[1] * 100, d: pose.size[2] * 100 };
    // the Stockwire product's model, else (once a fixture's own shape is ruled out, below) the one that
    // fits the item's look on the plan
    const model = paintedModel(showModels.value && d.stockwire_product_id ? models.value[String(d.stockwire_product_id)] : null, d);
    // A performer on the plot is drawn as a person posed for their role (utils/performerFigure.js),
    // feet on the floor, scaled to the item's height (1.75 m unless set). Unlike gear, a performer
    // faces the audience when the item is not turned: people are placed on a plan facing out.
    const performer = isPlotElement(d) && d.attributes?.element_type === 'performer';
    let drawn = model ? ctx.library.objectFor(model, sizeCm) : null;
    if (drawn) alike.push({ id: d.id, key: `${JSON.stringify(model)}|${sizeKey(sizeCm)}`, object: drawn });
    if (!drawn && performer) {
      const [body, minSize] = figure(roleOf(d), { name: figureName(d), look: lookOf(d) }, 'people');
      drawn = mergeByMaterial(three, body, mergeGeometries, { minSize });
      ctx.figures.set(d.id, { figure: drawn, device: d });
      drawn.position.y = -pose.size[1] / 2;
      drawn.scale.setScalar(pose.size[1] / 1.75);
      drawn.traverse((o) => {
        if (o.isMesh) o.userData.deviceId = d.id;
      });
      performers += 1;
    }
    // A choir is one item drawn as its singers in rows over the item's footprint (utils/choir.js),
    // facing the audience like a performer, with one name tag over the middle of the back row.
    if (!drawn && isPlotElement(d) && d.attributes?.element_type === 'choir') {
      const { count, rows, steps } = choirSize(d);
      const scale = pose.size[1] / 1.75;
      const floorY = -pose.size[1] / 2;
      drawn = new Group();
      let minSize = 0;
      choirSpots(count, rows, pose.size[0], pose.size[2], { steps }).forEach((spot, i) => {
        const [singer, least] = figure('standing', { look: choirLook(i) }, 'singers');
        minSize = least;
        singer.position.set(spot.x, floorY + spot.y, spot.z);
        singer.scale.setScalar(scale);
        drawn.add(singer);
      });
      // the rows behind the first on choir steps (utils/choir.js), so every face shows and is lit
      const risers = steps ? choirRisers(rows, pose.size[0], pose.size[2]) : [];
      for (const r of risers) {
        const step = new Mesh(new BoxGeometry(r.width, r.height, r.depth), new MeshStandardMaterial({ color: 0x3a3d42, roughness: 0.8 }));
        step.position.set(r.x, floorY + r.height / 2, r.z);
        drawn.add(step);
      }
      // the whole choir as a few meshes (one per colour), not ~40 per singer
      drawn = mergeByMaterial(three, drawn, mergeGeometries, { minSize });
      drawn.userData.labelY = pose.size[1] / 2 + 0.25 + (risers.at(-1)?.height || 0);
      setFigureName(three, drawn, d.attributes?.label || '');
      drawn.traverse((o) => {
        if (o.isMesh) o.userData.deviceId = d.id;
      });
      ctx.choirs = (ctx.choirs || 0) + count;
    }
    if (!drawn) drawn = fixtureShape(d, pose, sizeCm);
    // `model` without an object is a product that is a box in Stockwire too, or a file on its way
    const look = !drawn && !model && showModels.value ? paintedModel(plotModelFor(d), d) : null;
    if (look) {
      drawn = ctx.library.objectFor(look, sizeCm);
      // a moving head stands on its foot, and hangs from it when it is high up
      const hangs = !!look.hangs && pose.bottomCm - pose.floorCm >= 100;
      if (drawn && hangs) drawn.rotation.z = Math.PI;
      if (drawn) alike.push({ id: d.id, key: `${JSON.stringify(look)}|${hangs}|${sizeKey(sizeCm)}`, object: drawn });
    }
    // gear throws a shadow in a beam; a light fixture doesn't (the beam leaves from inside it)
    const casts = d.domain !== 'lighting';
    if (drawn) {
      // still hit by the raycaster (it ignores visibility), but not drawn: no draw call for it
      box.visible = false;
      drawn.traverse((o) => {
        if (!o.isMesh) return;
        o.castShadow = casts;
        o.receiveShadow = true;
      });
      group.add(drawn);
      if (!performer && d.attributes?.element_type !== 'choir') models3d += 1;
    } else {
      box.castShadow = casts;
      box.receiveShadow = true;
    }
    const attrs = d.attributes || {};
    box.userData = {
      deviceId: d.id,
      name: attrs.label || d.name,
      // a projection screen: the image has to fit it (its picture height is size_z_cm)
      screen: isPlotElement(d) && attrs.element_type === 'screen',
      widthCm: Number(attrs.width_cm) || 0,
      heightCm: Number(d.size_z_cm) || 0,
    };
    group.add(box);
    // light lands on a performer's body, not on the box around it
    if ((performer || d.attributes?.element_type === 'choir') && drawn) drawn.traverse((o) => o.isMesh && ctx.targets.push(o));
    else ctx.targets.push(box);
    // the front: three's -z, the plan's "up" at yaw 0
    const reach = Math.max(0.3, pose.size[2]);
    if (!performer) group.add(guide(new ArrowHelper(new Vector3(0, 0, -1), new Vector3(0, 0, -pose.size[2] / 2), reach, 0xffffff, 0.12, 0.08)));
    ctx.content.add(group);
    ctx.groups.set(d.id, group);
    // A raised object floats with no depth cue from above, so drop a line to the floor under it:
    // where it hangs and how high is then readable from any angle.
    if (pose.bottomCm - pose.floorCm > 1) {
      const [px, , pz] = pose.position;
      ctx.content.add(guide(lineOf([[px, pose.floorCm / 100, pz], [px, pose.bottomCm / 100, pz]], colour)));
    }
    objects += 1;
  }
  counts.models = models3d;
  // pars of one size and copies of one model as one instanced mesh per part (a big rig of the
  // same fixture is then a handful of draw calls, not hundreds); hidden while looked through
  const instances = instanceAlike(three, ctx.content, alike);
  ctx.instances = instances;
  stats.instanced = instances.instanced;
  if (through.value) instances.hide(through.value, true);
  counts.performers = performers;
  counts.singers = ctx.choirs;
  ctx.poses = poses;
  ctx.live.invalidate();
  // Trusses as 30 cm square bars between their ends, hang points as 30 cm cubes, at trim height.
  // View only: not hit-tested (a projector's throw passes under them, as it would past a truss
  // the plot knows nothing about the depth of), with a drop line to the floor like hung gear.
  let rigs = 0;
  for (const shape of props.rigging) {
    const pose = riggingPose(shape, { frame: props.frame, surfaces: props.surfaces });
    if (!pose) continue;
    const colour = new Color(RIGGING_STATUS_COLOR[shape.status] || RIGGING_STATUS_COLOR.unrated);
    const material = new MeshStandardMaterial({ color: colour });
    let mesh;
    if (pose.kind === 'line' && pose.points.length === 2) {
      const a = new Vector3(...pose.points[0].position);
      const b = new Vector3(...pose.points[1].position);
      const length = Math.max(0.05, a.distanceTo(b));
      mesh = new Mesh(new BoxGeometry(0.3, 0.3, length), material);
      mesh.position.copy(a.clone().add(b).multiplyScalar(0.5));
      mesh.lookAt(b);
    } else {
      mesh = new Mesh(new BoxGeometry(0.3, 0.3, 0.3), material);
      mesh.position.set(...pose.points[0].position);
    }
    mesh.userData = { rigging: shape.id, name: shape.name };
    ctx.content.add(mesh);
    for (const p of pose.points) {
      const [px, py, pz] = p.position;
      if (py - p.floorM > 0.01) ctx.content.add(guide(lineOf([[px, p.floorM, pz], [px, py, pz]], colour.getHex())));
    }
    rigs += 1;
  }
  counts.rigging = rigs;
  // Stand-in people, standing, facing the audience, when the plot has no performers of its own.
  // Light lands on them and they cast shadows, so face light can be judged; not tappable.
  let standIns = 0;
  if (people.value && !placedPerformers.value) {
    for (const [x, y, z] of standInSpots(props.frame, props.surfaces)) {
      const [standIn, minSize] = figure('standing', {}, 'people');
      const person = mergeByMaterial(three, standIn, mergeGeometries, { minSize });
      person.position.set(x, y, z);
      person.userData.standIn = true;
      ctx.content.add(person);
      person.traverse((o) => o.isMesh && ctx.targets.push(o));
      standIns += 1;
    }
  }
  counts.people = standIns;
  ctx.roofs.visible = showRoofs.value;
  ctx.walls.visible = showWalls.value;
  counts.surfaces = surfaces;
  counts.objects = objects;
  ctx.scene.updateMatrixWorld(true);
  results.value = props.views.map((v) => castView(v, poses.get(v.id), byId.get(v.id)));
  if (through.value && !results.value.some((r) => r.id === through.value && r.fov)) through.value = null;
  applyThrough();
}

// The lens as set on this plot item, within what the linked device can do: a camera's focal
// length (the element's focal_mm when in range, else the server's choice), a projector's zoom
// (the element's throw_ratio within the device's range; the widest when unset) and lens shift
// (the element's %, within the device's range; ±100 when the range is unknown, 0 when it has none).
function lensOf(view, device) {
  const attrs = device?.attributes || {};
  if (view.kind === 'camera') {
    const s = view.spec || {};
    const focalMin = num(s.focal_min_mm);
    const focalMax = Math.max(focalMin, num(s.focal_max_mm) ?? focalMin);
    const chosen = num(attrs.focal_mm);
    const focal = chosen != null && chosen >= focalMin && chosen <= focalMax ? chosen : num(s.focal_mm) ?? focalMin;
    return { focalMin, focalMax, focal };
  }
  const o = view.optics || {};
  const throwMin = num(o.throw_ratio_min);
  const throwMax = Math.max(throwMin, num(o.throw_ratio_max) ?? throwMin);
  const chosen = num(attrs.throw_ratio);
  const shiftVMax = num(o.lens_shift_v_max_pct);
  const shiftHMax = num(o.lens_shift_h_max_pct);
  const within = (v, max) => clamp(num(v) ?? 0, -(max ?? 100), max ?? 100);
  return {
    throwMin,
    throwMax,
    throwRatio: chosen != null ? clamp(chosen, throwMin, throwMax) : throwMin,
    shiftVMax,
    shiftHMax,
    shiftV: within(attrs.lens_shift_v_pct, shiftVMax),
    shiftH: within(attrs.lens_shift_h_pct, shiftHMax),
    keystoneVMax: num(o.keystone_v_max_deg),
    keystoneHMax: num(o.keystone_h_max_deg),
  };
}

// What a hit is, for the spill check: an object by id, a kind of surface, or nothing.
const hitKey = (hit) =>
  !hit ? 'none' : hit.object.userData.deviceId ? `object:${hit.object.userData.deviceId}` : hit.object.userData.surface;
const hitName = (hit) =>
  !hit ? t('optics.surface.none') : hit.object.userData.deviceId ? hit.object.userData.name : t(`optics.surface.${hit.object.userData.surface}`);

// Cast one camera / projector at the room: its outline, the corner lines, what the centre of the
// frame lands on and, for a projector, spill and keystone.
function castView(view, pose, device) {
  const result = { id: view.id, kind: view.kind, name: view.name, linked: view.linked, missing: [...view.missing], warnings: [] };
  if (!pose) return { ...result, missing: result.missing.length ? result.missing : ['placed'] };
  if (result.missing.length) return result;
  const lens = lensOf(view, device);
  const aspect = view.kind === 'camera' ? IMAGE_ASPECT : num(view.optics?.image_aspect_ratio) || IMAGE_ASPECT;
  const fov = view.kind === 'camera' ? cameraFov({ ...view.spec, focal_mm: lens.focal }) : projectorFov(lens.throwRatio, aspect);
  if (!fov) return { ...result, missing: view.kind === 'camera' ? ['focal_min_mm'] : ['throw_ratio_min'] };
  const shift = view.kind === 'projector' ? { x: lens.shiftH / 100, y: lens.shiftV / 100 } : { x: 0, y: 0 };
  const rays = viewRays(pose, fov, PER_EDGE, shift);
  const { Raycaster, Vector3, Group } = three;
  const caster = new Raycaster();
  caster.far = MAX_THROW_M;
  const targets = ctx.targets.filter((m) => m.userData.deviceId !== view.id);
  const origin = new Vector3(...rays.origin);
  const cast = (direction) => {
    caster.set(origin, new Vector3(...direction));
    return caster.intersectObjects(targets, false)[0] || null;
  };
  const endOf = (direction, hit) =>
    hit ? hit.point.toArray() : origin.clone().addScaledVector(new Vector3(...direction), MAX_THROW_M).toArray();
  const lines = new Group();
  lines.visible = !hiddenLines.value.has(view.id);
  ctx.views.add(lines);
  const colour = VIEW_COLOUR[view.kind];
  const cornerHits = rays.corners.map(cast);
  rays.corners.forEach((c, i) => lines.add(lineOf([rays.origin, endOf(c, cornerHits[i])], colour)));
  const borderHits = rays.border.map(cast);
  lines.add(lineOf(rays.border.map((d, i) => endOf(d, borderHits[i])), colour, true));
  const centre = cast(rays.centre);
  const out = {
    ...result,
    fov,
    aspect,
    lens,
    shift,
    origin: rays.origin,
    pose,
    elevationCm: Math.round(pose.bottomCm - pose.floorCm),
  };
  if (!centre) {
    if (view.kind === 'projector') out.warnings.push(t('optics.throwsPast'));
    return out;
  }
  const d = centre.distance;
  const data = centre.object.userData || {};
  out.distanceM = d;
  out.target = data.deviceId ? 'object' : data.surface;
  out.targetName = data.deviceId ? data.name : '';
  const m = (x) => x.toFixed(2);
  if (view.kind === 'camera') {
    const frameW = 2 * d * Math.tan((fov.h * Math.PI) / 360);
    out.sizeText = t('optics.frameSize', { w: m(frameW), h: m(frameW / IMAGE_ASPECT), mm: lens.focal });
    const limit = Number(view.spec?.max_distance_m);
    if (limit > 0 && d > limit) {
      out.status = 'beyond';
      out.warnings.push(t('optics.beyondLens', { m: limit }));
    }
    return out;
  }

  // Spill: the image's edge lands on more than one thing (a wall and the roof, past the screen
  // onto the wall behind it) or partly on nothing at all.
  const keys = new Map();
  for (const hit of [centre, ...borderHits]) if (!keys.has(hitKey(hit))) keys.set(hitKey(hit), hitName(hit));
  if (keys.size > 1) {
    out.spill = true;
    out.warnings.push(t(keys.has('none') ? 'optics.spillPast' : 'optics.spill', { targets: [...keys.values()].join(', ') }));
  }

  // Keystone, when all four corners are on one flat face: what is needed, what is left.
  const normals = cornerHits.map((h) => (h?.face ? h.face.normal.clone().transformDirection(h.object.matrixWorld) : null));
  const flat =
    cornerHits.every((h) => h && h.object === cornerHits[0].object) &&
    normals.every((n) => n && n.dot(normals[0]) > 0.9998) &&
    cornerHits.every((h) => Math.abs(h.point.clone().sub(cornerHits[0].point).dot(normals[0])) < 0.02);
  const k = flat
    ? keystoneOf(
        rays,
        cornerHits.map((h) => h.point.toArray()),
        normals[0].toArray(),
        aspect,
      )
    : null;
  const widthNow = k ? k.widthM : d / lens.throwRatio;
  out.sizeText = t('optics.imageSize', { w: m(widthNow), h: m(widthNow / aspect), ratio: lens.throwRatio.toFixed(2) });
  if (k) {
    out.keystone = k;
    const needed = Math.abs(k.v) >= KEYSTONE_NOTICE_DEG || Math.abs(k.h) >= KEYSTONE_NOTICE_DEG;
    out.keystoneText = needed
      ? t('optics.keystoneNeeded', { v: Math.abs(k.v).toFixed(1), h: Math.abs(k.h).toFixed(1), kept: k.keptPct.toFixed(0) })
      : t('optics.keystoneNone');
    if (needed) lines.add(lineOf(k.rect, KEYSTONE_COLOUR, true));
    const over = [
      ['v', lens.keystoneVMax],
      ['h', lens.keystoneHMax],
    ].filter(([axis, max]) => max != null && Math.abs(k[axis]) > max + 0.05);
    for (const [axis, max] of over) {
      out.warnings.push(t(`optics.keystoneBeyond.${axis}`, { need: Math.abs(k[axis]).toFixed(1), max }));
    }
  } else if (!out.spill) {
    out.keystoneText = t('optics.keystoneCurved');
  }
  if (data.screen) {
    const range = fillDistanceRangeM({
      throwMin: lens.throwMin,
      throwMax: lens.throwMax,
      screenWidthCm: data.widthCm,
      screenHeightCm: data.heightCm,
      aspect,
    });
    out.status = fitStatus(d, range);
    if (out.status && out.status !== 'fits') {
      out.warnings.push(t(`optics.${out.status === 'close' ? 'tooClose' : 'tooFar'}`, { min: m(range.minM), max: m(range.maxM) }));
    }
  }
  return out;
}

// Switch between orbiting and looking through a camera / projector. While looking through, its own
// box is hidden (the lens would be inside it) and the orbit controls are off. A projector's lens
// shift makes its frustum off-axis, so the projection is set from the frame's edges directly.
function applyThrough() {
  if (!ctx) return;
  for (const [id, group] of ctx.groups) group.visible = id !== through.value;
  for (const id of ctx.groups.keys()) ctx.instances?.hide(id, id === through.value);
  const r = results.value.find((x) => x.id === through.value && x.fov);
  if (!r) {
    ctx.throughCamera = null;
    ctx.controls.enabled = true;
    render();
    return;
  }
  const { PerspectiveCamera } = three;
  const near = 0.02;
  const view = new PerspectiveCamera(r.fov.v, r.aspect, near, 1000);
  view.position.set(...r.origin);
  view.rotation.set(...r.pose.rotation, r.pose.order);
  view.updateMatrixWorld(true);
  const tx = Math.tan((r.fov.h * Math.PI) / 360) * near;
  const ty = Math.tan((r.fov.v * Math.PI) / 360) * near;
  const sx = 2 * r.shift.x;
  const sy = 2 * r.shift.y;
  view.projectionMatrix.makePerspective(tx * (-1 + sx), tx * (1 + sx), ty * (1 + sy), ty * (-1 + sy), near, 1000);
  view.projectionMatrixInverse.copy(view.projectionMatrix).invert();
  view.userData.aspect = r.aspect;
  ctx.throughCamera = view;
  ctx.controls.enabled = false;
  render();
}

// --- camera presets and a saved picture -------------------------------------------------------
// Fly the orbit camera to a ready-made spot (utils/cameraPresets.js) over half a second.
let flight = null;
const cameraView = ref(''); // the preset last flown to, for tests
function setCamera(name) {
  if (!ctx) return;
  const spot = cameraPreset(name, props.frame, props.surfaces, { rigTop: rigTop() });
  if (!spot) return;
  if (name !== 'top' && name !== 'stage') {
    const { stage } = stageBox(props.frame, props.surfaces);
    spot.position = fitWidth(spot.position, spot.target, Math.max(4, stage.x1 - stage.x0), ctx.camera.aspect);
  }
  through.value = null;
  const { Vector3 } = three;
  const from = { position: ctx.camera.position.clone(), target: ctx.controls.target.clone() };
  const to = { position: new Vector3(...spot.position), target: new Vector3(...spot.target) };
  if (flight != null) cancelAnimationFrame(flight);
  const started = performance.now();
  const step = (now) => {
    if (!ctx) return;
    const k = Math.min(1, (now - started) / 500);
    const e = k * k * (3 - 2 * k);
    ctx.camera.position.lerpVectors(from.position, to.position, e);
    ctx.controls.target.lerpVectors(from.target, to.target, e);
    ctx.controls.update();
    render();
    flight = k < 1 ? requestAnimationFrame(step) : null;
  };
  flight = requestAnimationFrame(step);
  cameraView.value = name;
}
// The height of the highest fixture's lens in metres (0 with no fixtures), for the camera spots.
function rigTop() {
  let top = 0;
  for (const f of live.fixtures.value) {
    const pose = ctx?.poses.get(f.device.id);
    if (pose) top = Math.max(top, pose.position[1]);
  }
  return top;
}
// The view as it is now (looking through a camera included) as a PNG download.
function saveImage() {
  if (!ctx) return;
  render();
  // read straight after drawing, while the frame is still in the canvas
  const url = ctx.renderer.domElement.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = snapshotName(props.title);
  a.click();
}

// A tap (not a drag) on a camera or projector, or a lit fixture, in the scene opens its aim panel.
let pressed = null;
function onPointerDown(e) {
  pressed = { x: e.clientX, y: e.clientY };
}
function onPointerUp(e) {
  if (!ctx || !pressed || ctx.throughCamera) return;
  const moved = Math.hypot(e.clientX - pressed.x, e.clientY - pressed.y);
  pressed = null;
  if (moved > 5) return;
  const rect = ctx.renderer.domElement.getBoundingClientRect();
  const { Raycaster, Vector2 } = three;
  const caster = new Raycaster();
  const ndc = new Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
  caster.setFromCamera(ndc, ctx.camera);
  if (picking.value) {
    // the spot to aim at: the room or any gear in it, but not the fixture being aimed
    const spot = caster.intersectObjects(
      ctx.targets.filter((m) => !picking.value.id || m.userData.deviceId !== picking.value.id),
      false,
    )[0];
    if (spot) onPick(spot.point.clone());
    return;
  }
  const hit = caster.intersectObjects(
    ctx.targets.filter((m) => m.userData.deviceId),
    false,
  )[0];
  const id = hit?.object.userData.deviceId;
  if (id && (results.value.some((r) => r.id === id && r.lens) || fixtureAim(id))) aiming.value = id;
}

async function start() {
  await nextTick();
  const { WebGLRenderer, Scene, PerspectiveCamera, HemisphereLight, DirectionalLight, Group, Color, GridHelper } = three;
  let renderer;
  try {
    renderer = new WebGLRenderer({ antialias: true });
  } catch {
    webgl.value = 'false';
    return;
  }
  webgl.value = 'true';
  const el = host.value;
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = three.PCFSoftShadowMap;
  renderer.setSize(el.clientWidth, el.clientHeight);
  el.appendChild(renderer.domElement);
  const scene = new Scene();
  scene.background = new Color(0x10161b);
  // a soft light from the sky and a little bounce from the floor, so no side of the room is black
  const ambient = new HemisphereLight(0xe3ebf2, 0x3a3631, 1.1);
  scene.add(ambient);
  const sun = new DirectionalLight(0xffffff, 0.9);
  sun.position.set(10, 30, 20);
  scene.add(sun);
  const [cx, cy, cz] = sceneCentre(props.frame, props.surfaces);
  const span = Math.max(5, (props.frame?.width || 0) / 100, (props.frame?.height || 0) / 100);
  // just under the floor, so it shows around the room but not through the stage
  const grid = new GridHelper(span * 2, Math.round(span * 2), 0x3a4a5a, 0x26323d).translateX(cx).translateZ(cz).translateY(-0.01);
  grid.material.transparent = true;
  grid.material.opacity = 0.45;
  grid.material.depthWrite = false;
  scene.add(grid);
  const aspect = el.clientWidth / Math.max(1, el.clientHeight);
  const camera = new PerspectiveCamera(50, aspect, 0.05, 1000);
  // from behind the audience end, raised: the usual "looking at the stage" angle, pulled back on a
  // tall (phone) screen until the whole width is in view
  camera.position.set(...fitWidth([cx, cy + span * 0.8, cz + span * 1.2], [cx, cy, cz], span, aspect));
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(cx, cy, cz);
  controls.update();
  controls.addEventListener('change', render);
  const content = new Group();
  const roofs = new Group();
  const walls = new Group();
  const views = new Group();
  scene.add(content, roofs, walls, views);
  const observer = new ResizeObserver(() => {
    if (!ctx) return;
    renderer.setSize(el.clientWidth, el.clientHeight);
    camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
    camera.updateProjectionMatrix();
    render();
  });
  observer.observe(el);
  // A loaded .glb redraws the scene; until then its item shows its fallback (or the box).
  const library = createModelLibrary(three, { mergeGeometries, loadFile: modelFile, onChange: scheduleBuild });
  const liveLayer = createLiveLight(three);
  liveLayer.setHaze(haze.value);
  liveLayer.setShadows(shadows.value);
  scene.add(liveLayer.group);
  ctx = {
    renderer,
    scene,
    camera,
    controls,
    content,
    roofs,
    walls,
    views,
    targets: [],
    guides: [],
    groups: new Map(),
    bodies: new Map(),
    poses: new Map(),
    observer,
    throughCamera: null,
    library,
    live: liveLayer,
    ambient,
    grid,
    sun,
  };
  autoDetail.value = guessDetail();
  wentDown = false;
  liveLayer.setDetail(DETAIL[detail.value]);
  stats.casters = liveLayer.casting();
  if (renderer.getPixelRatio() > maxPixelRatio(detail.value, window.devicePixelRatio || 1)) {
    renderer.setPixelRatio(maxPixelRatio(detail.value, window.devicePixelRatio || 1));
    renderer.setSize(el.clientWidth, el.clientHeight);
  }
  stats.pixelRatio = renderer.getPixelRatio();
  build();
  if (props.jobId) {
    // links, utilities and the fixture library (the modes' 3D layouts), for the live light toggle;
    // the job's looks and recordings
    void live.prepare();
    void loadJobLooks();
    applyLive();
  }
  void loadModels();
}

const modelFile = (fileId) =>
  api.get(`/stockwire/product-models/files/${fileId}`, { responseType: 'arraybuffer' }).then((r) => r.data);

// Asks the API for the models of the Stockwire products on the plot that it hasn't answered for
// yet. Any failure (Stockwire down, not connected) just leaves boxes: the view works without it.
let modelsRequest = null;
async function loadModels() {
  const ids = [...new Set(effective.value.map((d) => d.stockwire_product_id).filter(Boolean).map(String))].filter(
    (id) => !(id in models.value),
  );
  if (!ids.length || modelsRequest) return;
  modelsRequest = api.get('/stockwire/product-models', { params: { ids: ids.join(',') } });
  try {
    const { data } = await modelsRequest;
    modelsAvailable.value = !!data.enabled;
    models.value = { ...models.value, ...Object.fromEntries(ids.map((id) => [id, data.models?.[id] ?? null])) };
    scheduleBuild();
  } catch {
    // keep the boxes; don't ask again for these ids while the dialog is open
    models.value = { ...models.value, ...Object.fromEntries(ids.map((id) => [id, null])) };
  } finally {
    modelsRequest = null;
  }
}

function stop() {
  if (frameRequest != null) cancelAnimationFrame(frameRequest);
  frameRequest = null;
  if (liveFrame != null) cancelAnimationFrame(liveFrame);
  liveFrame = null;
  if (flight != null) cancelAnimationFrame(flight);
  flight = null;
  // closed: stop asking the Link to listen (a page may keep the dialog mounted while hidden)
  live.stop();
  if (recorder.recording.value) recorder.stopRecording();
  recorder.stopPlayback();
  picking.value = null;
  if (!ctx) return;
  ctx.live.dispose();
  ctx.observer.disconnect();
  ctx.controls.dispose();
  for (const g of [ctx.content, ctx.roofs, ctx.walls, ctx.views]) disposeGroup(g);
  ctx.library.dispose();
  disposeGdtfModels();
  ctx.renderer.dispose();
  ctx.renderer.domElement.remove();
  ctx = null;
  through.value = null;
  aiming.value = null;
}

watch(lightOn, showGuides);
watch(() => [props.surfaces, effective.value, props.deviceScale, props.views, props.frame, props.rigging], scheduleBuild, { deep: true });
// the pages unmount the dialog when it closes, which can cut its hide transition short
onBeforeUnmount(stop);
watch(showModels, scheduleBuild);
// a fixture's drawn shape follows its mode's layout (a co-editor's change, or the library arriving)
watch(
  () => live.fixtures.value.map((f) => `${f.device.id}:${fixtureShapeOf(f.visual)}:${f.visual?.cells?.length || 0}:${hasGdtfModel(f)}`).join(','),
  scheduleBuild,
);
// a product added while the view is open gets its model asked for
watch(
  () => effective.value.map((d) => d.stockwire_product_id).join(','),
  () => ctx && void loadModels(),
);
watch(showRoofs, (v) => {
  if (ctx) ctx.roofs.visible = v;
  // beams land on roofs only while they are shown
  ctx?.live.invalidate();
  render();
});
// walls take part in the hit test only while shown, so toggling them re-casts the views
watch(showWalls, scheduleBuild);
watch(hiddenLines, scheduleBuild);
watch(through, applyThrough);
</script>

<style scoped>
.viewer-host {
  position: relative;
  min-height: 300px;
  overflow: hidden;
}
.viewer-stats {
  position: absolute;
  top: 6px;
  left: 6px;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.55);
  color: #e0e0e0;
  font: 11px/1.5 ui-monospace, monospace;
  pointer-events: none;
}
.views-panel {
  overflow-y: auto;
}
.views-panel--side {
  width: 320px;
  border-left: 1px solid rgba(255, 255, 255, 0.12);
}
.views-panel--below {
  max-height: 45vh;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
  transition: transform 0.15s ease-out;
}
.sheet-handle {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  justify-content: center;
  padding: 8px 0 6px;
  background: var(--ec-surface);
  touch-action: none;
  cursor: grab;
}
.sheet-handle__bar {
  width: 40px;
  height: 4px;
  border-radius: 2px;
  background: rgba(128, 128, 128, 0.6);
}
</style>
