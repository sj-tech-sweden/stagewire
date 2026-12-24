<template>
  <q-page padding>
    <EcPageHeader :title="t('venues.title')">
      <q-btn
        v-if="auth.canEdit"
        color="primary"
        icon="add"
        :label="t('venues.newVenue')"
        data-testid="new-venue"
        @click="openCreate"
      />
    </EcPageHeader>

    <q-card
      v-if="!venues.loading && !venues.venues.length"
      flat
      bordered
    >
      <q-card-section class="text-grey-7">
        {{ t('venues.empty') }}
      </q-card-section>
    </q-card>

    <template v-else>
      <div class="row q-gutter-sm q-mb-md items-center">
        <q-input
          v-model="venueSearch"
          data-view-ok
          :placeholder="t('venues.searchPlaceholder')"
          dense
          outlined
          clearable
          class="col"
        >
          <template #append>
            <q-icon name="search" />
          </template>
        </q-input>
        <q-select
          v-model="venueFootprintFilter"
          data-view-ok
          :options="footprintFilterOptions"
          emit-value
          map-options
          clearable
          dense
          outlined
          :label="t('venues.filterFootprint')"
          style="min-width: 180px"
        />
        <q-select
          v-model="venueStageFilter"
          data-view-ok
          :options="stageFilterOptions"
          emit-value
          map-options
          clearable
          dense
          outlined
          :label="t('venues.filterStage')"
          style="min-width: 180px"
        />
      </div>
      <q-list
        v-if="filteredVenues.length"
        bordered
        separator
        class="rounded-borders"
      >
        <q-item
          v-for="v in filteredVenues"
          :key="v.id"
          v-ripple
          clickable
          @click="openEdit(v)"
        >
          <q-item-section avatar>
            <q-avatar
              rounded
              size="48px"
            >
              <img
                v-if="v.background_image_url"
                :src="fullImageUrl(v.background_image_url)"
                alt=""
              >
              <q-icon
                v-else
                name="meeting_room"
              />
            </q-avatar>
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ v.name }}</q-item-label>
            <q-item-label caption>
              {{ t('venues.sizeSummary', { w: v.venue_width_cm, h: v.venue_height_cm }) }}
              · {{ t('venues.stageSummary', { w: v.stage_width_cm, h: v.stage_height_cm }) }}
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <div class="row items-center no-wrap">
              <q-btn
                flat
                round
                dense
                icon="architecture"
                color="primary"
                :aria-label="t('venues.openBaseRig')"
                @click.stop="openBaseRig(v)"
              />
              <q-btn
                v-if="auth.canEdit"
                flat
                round
                dense
                icon="delete"
                color="negative"
                :aria-label="t('common.delete')"
                @click.stop="confirmDelete(v)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
      <div
        v-else
        class="text-grey-7 q-pa-md"
      >
        {{ t('venues.noResults') }}
      </div>
    </template>

    <q-dialog
      v-model="dialog"
      persistent
      :maximized="$q.screen.lt.sm"
    >
      <q-card style="width: 95vw; max-width: 1320px">
        <q-card-section class="text-h6">
          {{ editingId ? t('venues.editVenue') : t('venues.newVenue') }}
        </q-card-section>

        <q-card-section class="q-gutter-md">
          <q-input
            v-model="form.name"
            :label="t('venues.fieldName')"
            :rules="[(val) => !!val || t('common.required')]"
          />

          <div class="row q-gutter-xs q-mb-xs items-center wrap">
            <q-btn
              dense
              no-caps
              :color="drawFootprint ? 'primary' : 'grey-7'"
              :flat="!drawFootprint"
              icon="draw"
              :label="t('venues.geometry.drawFootprint')"
              @click="onDrawFootprint"
            />
            <q-btn
              dense
              no-caps
              :color="drawStage ? 'primary' : 'grey-7'"
              :flat="!drawStage"
              icon="draw"
              :label="t('venues.geometry.drawStage')"
              @click="onDrawStage"
            />
            <q-btn
              dense
              no-caps
              flat
              color="grey-7"
              icon="delete_sweep"
              :label="t('venues.geometry.clear')"
              :disable="form.footprint_shape !== 'custom_polygon' && form.stage_shape !== 'custom_polygon'"
              @click="clearAll"
            />
            <q-btn
              dense
              no-caps
              flat
              color="grey-7"
              icon="pin_drop"
              :label="t('venues.geometry.editFootprintCorners')"
              :disable="form.footprint_shape !== 'custom_polygon'"
              data-test="edit-footprint-corners"
              @click="cornersOpen = 'footprint'"
            />
            <q-btn
              dense
              no-caps
              flat
              color="grey-7"
              icon="pin_drop"
              :label="t('venues.geometry.editStageCorners')"
              :disable="form.stage_shape !== 'custom_polygon'"
              data-test="edit-stage-corners"
              @click="cornersOpen = 'stage'"
            />
          </div>

          <PolygonPointsDialog
            :model-value="cornersOpen !== null"
            :title="cornersOpen === 'stage' ? t('venues.geometry.editStageCorners') : t('venues.geometry.editFootprintCorners')"
            :hint="cornersOpen === 'stage' ? t('venues.geometry.stageCornersHint') : t('venues.geometry.footprintCornersHint')"
            :polygon="cornersOpen === 'stage' ? form.stage_polygon : form.footprint_polygon"
            @update:model-value="(open) => !open && (cornersOpen = null)"
            @save="onCornersSaved"
          />
          <!-- Plan (top-down: footprint, stage, outlines) or section (a cut showing heights). -->
          <q-btn-toggle
            v-model="view"
            dense
            no-caps
            unelevated
            toggle-color="primary"
            :options="[
              { label: t('venues.surfaces.planView'), value: 'plan', icon: 'map' },
              { label: t('venues.surfaces.sectionView'), value: 'section', icon: 'vertical_split' },
            ]"
            data-testid="venue-view"
          />
          <!-- CAD-style drawing aids for whatever is being drawn (footprint, stage, a roof/floor):
               a wall length (the next corner lands that far away, turned towards the pointer), an
               optional angle, and Add corner to place it from the numbers alone (phones). -->
          <div
            v-if="anyDrawing"
            class="row items-center q-col-gutter-sm"
            data-testid="draw-aids"
          >
            <NumberField
              v-model="drawLength"
              live
              nullable
              cm
              :min="0"
              clearable
              class="col-6 col-sm-2"
              :label="t('venues.draw.length')"
              suffix="cm"
              data-testid="draw-length"
            />
            <NumberField
              v-model="drawAngle"
              live
              nullable
              clearable
              class="col-6 col-sm-2"
              :label="t('venues.draw.angle')"
              suffix="°"
              data-testid="draw-angle"
            />
            <div class="col-auto">
              <q-btn
                dense
                no-caps
                outline
                icon="add_location_alt"
                :label="t('venues.draw.addCorner')"
                :disable="!(drawLength > 0) || drawAngle == null || drawAngle === ''"
                data-testid="draw-add-corner"
                @click="geometryCanvas?.addTypedCorner()"
              />
            </div>
            <div class="col-12 col-sm text-caption text-grey-6">
              {{ t('venues.draw.hint') }}
            </div>
          </div>
          <SurfaceSectionCanvas
            v-if="view === 'section'"
            v-model:cut="cut"
            :surfaces="effectiveList"
            :width="extent.w"
            :depth="extent.h"
            :selected-id="selectedSurface"
            @select="(id) => (selectedSurface = id)"
            @surface-change="onSurfaceChange"
          />
          <VenueGeometryCanvas
            v-else
            ref="geometryCanvas"
            :venue-width="form.venue_width_cm"
            :venue-height="form.venue_height_cm"
            :stage-x="form.stage_x_cm"
            :stage-y="form.stage_y_cm"
            :stage-w="form.stage_width_cm"
            :stage-h="form.stage_height_cm"
            :footprint-shape="form.footprint_shape"
            :footprint-polygon="form.footprint_polygon"
            :stage-shape="form.stage_shape"
            :stage-polygon="form.stage_polygon"
            :stairs="form.stage_stairs"
            :deck-height="Number(form.stage_deck_height_cm) || 0"
            :draw-footprint="drawFootprint"
            :draw-stage="drawStage"
            :surfaces="effectiveList"
            :surface-id="selectedSurface"
            :draw-surface="!!drawingSurface"
            :cut="selectedSurface ? cut : null"
            :draw-length="Number(drawLength) || 0"
            :draw-angle="drawAngle === '' || drawAngle == null ? null : Number(drawAngle)"
            @change="onGeometryChange"
            @surface-change="onSurfaceChange"
            @select-surface="onSelectSurface"
          />

          <div class="text-subtitle2">
            {{ t('venues.geometrySection') }}
          </div>
          <div class="row q-gutter-sm">
            <q-select
              v-model="form.footprint_shape"
              :options="footprintShapeOptions"
              emit-value
              map-options
              :label="t('venues.footprintShape')"
              dense
              class="col"
              @update:model-value="onFootprintShapeChange"
            />
            <q-select
              v-model="form.stage_shape"
              :options="stageShapeOptions"
              emit-value
              map-options
              :label="t('venues.stageShape')"
              dense
              class="col"
              @update:model-value="onStageShapeChange"
            />
          </div>

          <template v-if="form.footprint_shape !== 'custom_polygon'">
            <div class="text-subtitle2">
              {{ t('venues.venueSize') }}
            </div>
            <div class="row q-gutter-sm">
              <NumberField
                v-model="form.venue_width_cm"
                live
                nullable
                cm
                :label="t('venues.venueWidth')"
                class="col"
              />
              <NumberField
                v-model="form.venue_height_cm"
                live
                nullable
                cm
                :label="t('venues.venueHeight')"
                class="col"
              />
            </div>
          </template>

          <div class="text-subtitle2">
            {{ t('venues.stageSection') }}
          </div>
          <div class="row q-gutter-sm">
            <NumberField
              v-model="form.stage_x_cm"
              live
              nullable
              cm
              :label="t('venues.stageX')"
              class="col"
            />
            <NumberField
              v-model="form.stage_y_cm"
              live
              nullable
              cm
              :label="t('venues.stageY')"
              class="col"
            />
          </div>
          <template v-if="form.stage_shape !== 'custom_polygon'">
            <div class="row q-gutter-sm">
              <NumberField
                v-model="form.stage_width_cm"
                live
                nullable
                cm
                :label="t('venues.stageWidth')"
                class="col"
              />
              <NumberField
                v-model="form.stage_height_cm"
                live
                nullable
                cm
                :label="t('venues.stageHeight')"
                class="col"
              />
            </div>
          </template>

          <NumberField
            v-model="form.ceiling_height_cm"
            live
            nullable
            cm
            :min="0"
            :label="t('venues.ceilingHeight')"
            :hint="form.surfaces.length ? t('venues.surfaces.ceilingStillUsed') : t('venues.ceilingHeightHint')"
            data-test="ceiling-height"
          />
          <div class="text-subtitle2">
            {{ t('venues.stairsSection') }}
          </div>
          <NumberField
            v-model="form.stage_deck_height_cm"
            live
            nullable
            cm
            :min="0"
            :label="t('venues.deckHeight')"
            data-test="deck-height"
          />
          <q-card
            v-for="(stair, i) in form.stage_stairs"
            :key="stair.id"
            flat
            bordered
            class="q-pa-sm"
            data-test="stair-row"
          >
            <div class="row q-col-gutter-xs">
              <NumberField
                v-model="stair.x"
                cm
                class="col-6 col-sm-3"
                :label="t('venues.stairX')"
              />
              <NumberField
                v-model="stair.y"
                cm
                class="col-6 col-sm-3"
                :label="t('venues.stairY')"
              />
              <NumberField
                v-model="stair.w"
                cm
                class="col-6 col-sm-3"
                :label="t('venues.stairWidth')"
              />
              <NumberField
                v-model="stair.h"
                cm
                class="col-6 col-sm-3"
                :label="t('venues.stairLength')"
              />
              <NumberField
                v-model="stair.steps"
                live
                nullable
                integer
                :min="1"
                :max="20"
                class="col-6 col-sm-4"
                :label="t('venues.stairSteps')"
              />
              <q-select
                v-model="stair.dir"
                :options="stairDirOptions"
                emit-value
                map-options
                dense
                class="col-6 col-sm-5"
                :label="t('venues.stairDir')"
              />
              <div class="col-12 col-sm-3 flex flex-center">
                <q-btn
                  flat
                  dense
                  color="negative"
                  icon="delete"
                  :aria-label="t('venues.removeStair')"
                  @click="form.stage_stairs.splice(i, 1)"
                />
              </div>
            </div>
          </q-card>
          <div class="row items-center q-gutter-sm">
            <q-btn
              dense
              no-caps
              outline
              icon="add"
              :label="t('venues.addStair')"
              data-test="add-stair"
              @click="addStair"
            />
            <span
              v-if="form.stage_stairs.length"
              class="text-caption text-grey"
              data-test="stairs-summary"
            >
              {{ stairsSummary }}
            </span>
          </div>

          <VenueSurfacesPanel
            v-model="form.surfaces"
            v-model:selected="selectedSurface"
            :drawing-id="drawingSurface"
            :source="surfaceSource"
            @update:drawing-id="onDrawSurface"
            @edit-corners="(id) => (surfaceCornersId = id)"
          />
          <VenueWallsPanel
            v-model:has-walls="form.has_walls"
            v-model:wall-sides="form.wall_sides"
            :source="surfaceSource"
          />
          <PolygonPointsDialog
            :model-value="surfaceCornersId !== null"
            :title="t('venues.surfaces.cornersOf', { name: cornersSurface?.name || '' })"
            :hint="t('venues.surfaces.cornersHint')"
            :polygon="cornersSurface?.polygon || []"
            @update:model-value="(open) => !open && (surfaceCornersId = null)"
            @save="onSurfaceCornersSaved"
          />

          <div>
            <q-file
              :model-value="null"
              accept="image/*"
              :label="t('venues.uploadFloorPlan')"
              dense
              clearable
              :loading="uploading"
              @update:model-value="onFloorPlanPicked"
            >
              <template #append>
                <q-icon name="image" />
              </template>
            </q-file>
            <div
              v-if="form.background_image_url"
              class="row items-center q-gutter-sm q-mt-xs"
            >
              <img
                :src="fullImageUrl(form.background_image_url)"
                alt=""
                style="max-width: 160px; max-height: 110px; border-radius: 4px"
              >
              <q-btn
                flat
                dense
                round
                icon="delete"
                color="negative"
                :aria-label="t('venues.removeFloorPlan')"
                @click="form.background_image_url = ''"
              />
            </div>
          </div>

          <div class="row items-start q-gutter-xs">
            <NotesDisplay
              v-if="form.notes"
              class="col"
              :notes="form.notes"
              :rows="3"
            />
            <q-btn
              dense
              flat
              no-caps
              size="sm"
              :icon="form.notes ? 'edit' : 'add'"
              :label="form.notes ? undefined : t('venues.fieldNotes')"
              :aria-label="t('workspace.editNotes')"
              data-testid="venue-edit-notes"
              @click="notesOpen = true"
            />
          </div>

          <div
            v-if="editingId"
            class="q-pa-sm rounded-borders bg-grey-2 text-grey-10"
          >
            <div class="text-subtitle2">
              {{ t('venues.propagateTitle') }}
            </div>
            <div class="text-body2 q-mb-sm">
              {{ t('venues.propagateHint') }}
            </div>
            <div class="row q-gutter-sm">
              <q-btn
                outline
                no-caps
                :label="t('venues.propagateAll')"
                :loading="propagating"
                @click="propagate('all')"
              />
              <q-btn
                outline
                no-caps
                :label="t('venues.propagateNewer')"
                :loading="propagating"
                @click="propagate('newer')"
              />
            </div>
            <!-- sockets a job had already patched to something else: the job kept its patch and the
                 venue's hop was added without that socket (issue #267) -->
            <q-banner
              v-if="propagateConflicts.length"
              dense
              rounded
              class="bg-orange-2 text-grey-10 q-mt-sm"
              data-testid="venue-propagate-conflicts"
            >
              <template #avatar>
                <q-icon
                  name="warning"
                  color="orange-9"
                />
              </template>
              <div class="text-weight-medium">
                {{ t('venues.propagateConflicts') }}
              </div>
              <div
                v-for="(c, i) in propagateConflicts"
                :key="i"
                class="text-body2"
                data-testid="venue-propagate-conflict"
              >
                {{ t('venues.propagateConflict', { job: c.job_title, device: c.device, socket: c.socket, venue: c.venue, owner: c.job }) }}
              </div>
            </q-banner>
            <q-banner
              dense
              rounded
              role="status"
              class="bg-blue-grey-2 text-blue-grey-10 text-weight-medium q-mt-sm"
            >
              <template #avatar>
                <q-icon
                  name="update"
                  color="blue-grey-10"
                />
              </template>
              {{ lastPropagatedText }}
            </q-banner>
          </div>
        </q-card-section>

        <q-card-actions align="right">
          <q-btn
            flat
            :label="t('common.cancel')"
            @click="dialog = false"
          />
          <q-btn
            v-if="auth.canEdit"
            color="primary"
            :label="t('common.save')"
            :disable="!form.name.trim()"
            :loading="saving"
            @click="save"
          />
        </q-card-actions>
      </q-card>

      <!-- Shared markdown editor for venue notes; nested inside the venue edit dialog. -->
      <MarkdownEditorDialog
        v-model="notesOpen"
        :title="t('venues.fieldNotes')"
        :value="form.notes || ''"
        @save="(text) => (form.notes = text)"
      />
    </q-dialog>
  </q-page>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useRouter } from 'vue-router';
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue';
import { useConfirm } from '@/composables/useConfirm';
import { api } from '@/boot/api';
import { getApiBaseUrl } from '@/utils/runtime-config';
import { frameFromVenue, polygonBounds, stageAreas } from '@/utils/plotFrame';
import { useVenuesStore } from '@/stores/venues';
import { useAuthStore } from '@/stores/auth';
import VenueGeometryCanvas from '@/components/VenueGeometryCanvas.vue';
import SurfaceSectionCanvas from '@/components/SurfaceSectionCanvas.vue';
import VenueSurfacesPanel from '@/components/VenueSurfacesPanel.vue';
import VenueWallsPanel from '@/components/VenueWallsPanel.vue';
import {
  DEFAULT_WALL_MATERIAL,
  effectiveSurfaces,
  forSave,
  setPolygon,
  sourceOf,
  storedFromDerived,
  wallList,
} from '@/utils/surfaces';
import NumberField from '@/components/NumberField.vue';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { formatDateTime } from '@/utils/datetime';
import { apiErrorText } from '@/utils/errors';

const { t } = useI18n({ useScope: 'global' });
const auth = useAuthStore();
const $q = useQuasar();
const confirm = useConfirm();
const router = useRouter();
const venues = useVenuesStore();

function openBaseRig(v) {
  router.push({ path: `/venues/${v.id}/base-rig` });
}

const dialog = ref(false);
const editingId = ref(null);
const editingVenue = ref(null);
const saving = ref(false);
const uploading = ref(false);
const propagating = ref(false);
// what the last "Update jobs" could not copy because the job already used the socket
const propagateConflicts = ref([]);
// Venue notes editor is the shared MarkdownEditorDialog, nested inside the venue edit dialog.
const notesOpen = ref(false);
// Draw mode is owned by the parent so activating "Draw" can also flip the matching
// shape to custom_polygon. Without that flip, the clicked points are appended to an
// array that is never rendered, so the canvas would appear to do nothing.
const drawFootprint = ref(false);
const drawStage = ref(false);
// which polygon's corners are being typed in ('footprint' | 'stage' | null), see PolygonPointsDialog
const cornersOpen = ref(null);
// Routed through onGeometryChange so the venue/stage size fields follow the new outline exactly as
// they do after a drag.
function onCornersSaved(points) {
  onGeometryChange(cornersOpen.value === 'stage' ? { stage_polygon: points } : { footprint_polygon: points });
}

const EMPTY = {
  name: '',
  notes: '',
  venue_width_cm: 0,
  venue_height_cm: 0,
  stage_x_cm: 0,
  stage_y_cm: 0,
  stage_width_cm: 0,
  stage_height_cm: 0,
  footprint_shape: 'rectangular',
  stage_shape: 'proscenium',
  footprint_polygon: [],
  stage_polygon: [],
  stage_deck_height_cm: 0,
  ceiling_height_cm: 0,
  stage_stairs: [],
  surfaces: [],
  has_walls: true,
  wall_sides: [],
  background_image_url: '',
};
const form = reactive({ ...EMPTY });

// --- roofs and floors (#269) ---------------------------------------------------------------------
// `form.surfaces` is what gets saved: empty = derived from the fields above (as the API does), so a
// venue nobody draws keeps reading as before. The effective list (stored or derived, plus the
// stairs) is recomputed from the form, so the outlines follow the footprint/deck while editing.
const view = ref('plan');
// drawing aids (see the draw-aids row); kept between outlines, as a CAD tool keeps its last length
const geometryCanvas = ref(null);
const drawLength = ref(null);
const drawAngle = ref(null);
const anyDrawing = computed(() => drawFootprint.value || drawStage.value || !!drawingSurface.value);
const selectedSurface = ref(null);
const drawingSurface = ref(null);
const cut = ref({ axis: 'y', pos: 0 });
const surfaceSource = computed(() => sourceOf(form));
const effectiveList = computed(() => effectiveSurfaces(surfaceSource.value));
const extent = computed(() => {
  const pts = effectiveList.value.flatMap((x) => x.polygon);
  return {
    w: Math.max(100, ...pts.map((p) => p[0])),
    h: Math.max(100, ...pts.map((p) => p[1])),
  };
});
// Typed-in corners (PolygonPointsDialog): measured coordinates instead of dragging. The plane is
// kept, so a sloped roof keeps its pitch and the new corners take its heights. Fewer than 3 corners
// is not an outline; the dialog's empty save is ignored rather than deleting the surface.
const surfaceCornersId = ref(null);
const cornersSurface = computed(() => form.surfaces.find((x) => x.id === surfaceCornersId.value) || null);
function onSurfaceCornersSaved(points) {
  const surface = cornersSurface.value;
  if (!surface || points.length < 3) return;
  onSurfaceChange(setPolygon(surface, points));
  if (drawingSurface.value === surface.id) drawingSurface.value = null;
}
// An outline tapped on the plan. While the venue's surfaces are still derived, editing one means
// storing them first (same ids, so nothing on the plot moves), then selecting it.
function onSelectSurface(id) {
  if (!id || id.startsWith('stair:')) return;
  if (!form.surfaces.length) form.surfaces = storedFromDerived(surfaceSource.value);
  if (form.surfaces.some((x) => x.id === id)) selectedSurface.value = id;
}
function onSurfaceChange(next) {
  form.surfaces = form.surfaces.map((x) => (x.id === next.id ? next : x));
}
// Drawing a surface's outline happens on the plan, and excludes the footprint/stage draw modes.
function onDrawSurface(id) {
  drawingSurface.value = id;
  if (id) {
    view.value = 'plan';
    stopOtherDrawing(null);
  }
}
function resetSurfaceEditor() {
  // a draw left on in the last venue opened must not carry over (nor its kept-aside outline)
  drawFootprint.value = false;
  drawStage.value = false;
  beforeDraw.footprint = null;
  beforeDraw.stage = null;
  view.value = 'plan';
  selectedSurface.value = null;
  drawingSurface.value = null;
  surfaceCornersId.value = null;
  cut.value = { axis: 'y', pos: Math.round((Number(form.venue_width_cm) || 1000) / 2) };
}

const stairDirOptions = ['front', 'back', 'left', 'right'].map((value) => ({
  value,
  label: t(`venues.stairDirs.${value}`),
}));
// A new stair starts at the front edge of the stage, centred, 120 cm wide: the usual place, and
// the row's numbers are then adjusted (or moved anywhere on the stage).
function addStair() {
  const frame = frameFromVenue(form);
  form.stage_stairs.push({
    id: `stair-${Date.now().toString(36)}-${form.stage_stairs.length}`,
    x: Math.max(0, Math.round(frame.stageW / 2 - 60)),
    y: Math.round(frame.stageH),
    w: 120,
    h: 90,
    steps: 3,
    dir: 'front',
  });
}
// Floor numbers for the stairs, from the same geometry the canvas draws.
const stairsSummary = computed(() => {
  const g = stageAreas(frameFromVenue({ ...form, stage_stairs: form.stage_stairs }));
  const m2 = (cm2) => (cm2 / 10000).toFixed(1);
  return t('venues.stairsSummary', { stage: m2(g.stageArea), stairs: m2(g.stairArea), floor: m2(g.floorArea) });
});

const footprintShapeOptions = [
  { value: 'rectangular', label: t('venues.footprintShapes.rectangular') },
  { value: 'arena_circular', label: t('venues.footprintShapes.arena_circular') },
  { value: 'amphitheater', label: t('venues.footprintShapes.amphitheater') },
  { value: 'custom_polygon', label: t('venues.footprintShapes.custom_polygon') },
];
const stageShapeOptions = [
  { value: 'proscenium', label: t('venues.stageShapes.proscenium') },
  { value: 'thrust', label: t('venues.stageShapes.thrust') },
  { value: 'arena_center', label: t('venues.stageShapes.arena_center') },
  { value: 'runway', label: t('venues.stageShapes.runway') },
  { value: 'custom_polygon', label: t('venues.stageShapes.custom_polygon') },
];

const venueSearch = ref('');
const venueFootprintFilter = ref(null);
const venueStageFilter = ref(null);

const footprintFilterOptions = [
  { value: 'rectangular', label: t('venues.footprintShapes.rectangular') },
  { value: 'arena_circular', label: t('venues.footprintShapes.arena_circular') },
  { value: 'amphitheater', label: t('venues.footprintShapes.amphitheater') },
  { value: 'custom_polygon', label: t('venues.footprintShapes.custom_polygon') },
];
const stageFilterOptions = [
  { value: 'proscenium', label: t('venues.stageShapes.proscenium') },
  { value: 'thrust', label: t('venues.stageShapes.thrust') },
  { value: 'arena_center', label: t('venues.stageShapes.arena_center') },
  { value: 'runway', label: t('venues.stageShapes.runway') },
];

const filteredVenues = computed(() => {
  const term = venueSearch.value.trim().toLowerCase();
  return venues.venues.filter(
    (v) =>
      (!venueFootprintFilter.value || v.footprint_shape === venueFootprintFilter.value) &&
      (!venueStageFilter.value || v.stage_shape === venueStageFilter.value) &&
      (!term || v.name.toLowerCase().includes(term)),
  );
});

const lastPropagatedText = computed(() => {
  const at = editingVenue.value?.propagated_at;
  if (!at) return t('venues.neverPropagated');
  // Fixed YYYY-MM-DD HH:mm (24h) so the timestamp matches the picker's date format and is
  // not reformatted by the browser locale (which previously showed 12h in Swedish).
  return t('venues.lastPropagated', { date: formatDateTime(at) });
});

function fullImageUrl(value) {
  if (!value) return value;
  if (/^https?:\/\//i.test(value)) return value;
  return getApiBaseUrl() + value;
}

function openCreate() {
  editingId.value = null;
  editingVenue.value = null;
  propagateConflicts.value = [];
  // fresh arrays: EMPTY's own must never be the ones the dialog edits in place
  Object.assign(form, EMPTY, { stage_stairs: [], surfaces: [], wall_sides: [] });
  resetSurfaceEditor();
  dialog.value = true;
}

function openEdit(v) {
  editingId.value = v.id;
  editingVenue.value = v;
  propagateConflicts.value = [];
  Object.assign(form, {
    name: v.name,
    notes: v.notes || '',
    venue_width_cm: v.venue_width_cm,
    venue_height_cm: v.venue_height_cm,
    stage_x_cm: v.stage_x_cm,
    stage_y_cm: v.stage_y_cm,
    stage_width_cm: v.stage_width_cm,
    stage_height_cm: v.stage_height_cm,
    footprint_shape: v.footprint_shape || 'rectangular',
    stage_shape: v.stage_shape || 'proscenium',
    footprint_polygon: v.footprint_polygon || [],
    stage_polygon: v.stage_polygon || [],
    stage_deck_height_cm: v.stage_deck_height_cm || 0,
    ceiling_height_cm: v.ceiling_height_cm || 0,
    // deep copy: the dialog edits rows in place and must not touch the stored venue until saved
    stage_stairs: (v.stage_stairs || []).map((st) => ({ ...st })),
    surfaces: (v.surfaces || []).map((x) => ({
      ...x,
      polygon: x.polygon.map((pt) => [...pt]),
      heights_cm: [...x.heights_cm],
    })),
    has_walls: v.has_walls !== false,
    wall_sides: (v.wall_sides || []).map((w) => ({ ...w })),
    background_image_url: v.background_image_url || '',
  });
  resetSurfaceEditor();
  dialog.value = true;
}

// The canvas emits a partial of the geometry fields; merge it back into the form
// so the numeric inputs and the drawing always agree.
function onGeometryChange(partial) {
  Object.assign(form, partial);
}

// When a shape becomes a drawn polygon, seed a default rectangle so there is
// something to edit. When it goes back to a preset, keep the drawn size as the
// rectangular footprint/stage and drop the now-unused polygon.
function defaultRectPolygon(w, h) {
  const cw = Math.max(1, w);
  const ch = Math.max(1, h);
  return [
    [0, 0],
    [cw, 0],
    [cw, ch],
    [0, ch],
  ];
}

function onFootprintShapeChange(val) {
  if (val === 'custom_polygon') {
    if (!form.footprint_polygon || form.footprint_polygon.length < 3) {
      const w = form.venue_width_cm > 0 ? form.venue_width_cm : 1000;
      const h = form.venue_height_cm > 0 ? form.venue_height_cm : 800;
      form.footprint_polygon = defaultRectPolygon(w, h);
    }
  } else if (form.footprint_polygon && form.footprint_polygon.length >= 3) {
    const b = polygonBounds(form.footprint_polygon);
    form.venue_width_cm = Math.round(b.w);
    form.venue_height_cm = Math.round(b.h);
    form.footprint_polygon = [];
  }
  form.footprint_shape = val;
}

function onStageShapeChange(val) {
  if (val === 'custom_polygon') {
    if (!form.stage_polygon || form.stage_polygon.length < 3) {
      const w = form.stage_width_cm > 0 ? form.stage_width_cm : 300;
      const h = form.stage_height_cm > 0 ? form.stage_height_cm : 200;
      form.stage_polygon = defaultRectPolygon(w, h);
    }
  } else if (form.stage_polygon && form.stage_polygon.length >= 3) {
    const b = polygonBounds(form.stage_polygon);
    form.stage_width_cm = Math.round(b.w);
    form.stage_height_cm = Math.round(b.h);
    form.stage_polygon = [];
  }
  form.stage_shape = val;
}

// Entering draw mode flips the matching shape to custom_polygon (and seeds a default
// rectangle the first time) so the freshly drawn outline is actually rendered. The two
// draw modes are mutually exclusive.
//
// Drawing starts from an empty outline: the first click is the first corner (seeding a rectangle
// meant the first click extended a shape nobody drew). What was there is kept aside and put back
// if drawing stops with fewer than 3 corners. An existing outline is edited without Draw, by
// dragging its corners and the "+" on its edges.
const beforeDraw = { footprint: null, stage: null };
function startDraw(kind) {
  const shape = `${kind}_shape`;
  const polygon = `${kind}_polygon`;
  beforeDraw[kind] = { [shape]: form[shape], [polygon]: form[polygon] };
  form[shape] = 'custom_polygon';
  form[polygon] = [];
}
function endDraw(kind) {
  const saved = beforeDraw[kind];
  beforeDraw[kind] = null;
  if (saved && form[`${kind}_polygon`].length < 3) Object.assign(form, saved);
}
function stopOtherDrawing(kind) {
  if (kind !== 'footprint' && drawFootprint.value) {
    drawFootprint.value = false;
    endDraw('footprint');
  }
  if (kind !== 'stage' && drawStage.value) {
    drawStage.value = false;
    endDraw('stage');
  }
}
function onDrawFootprint() {
  if (drawFootprint.value) {
    drawFootprint.value = false;
    endDraw('footprint');
    return;
  }
  stopOtherDrawing('footprint');
  drawingSurface.value = null;
  startDraw('footprint');
  drawFootprint.value = true;
}

function onDrawStage() {
  if (drawStage.value) {
    drawStage.value = false;
    endDraw('stage');
    return;
  }
  stopOtherDrawing('stage');
  drawingSurface.value = null;
  startDraw('stage');
  drawStage.value = true;
}

// Clears any drawn polygons and returns both shapes to their rectangular presets.
function clearAll() {
  drawFootprint.value = false;
  drawStage.value = false;
  if (form.footprint_shape === 'custom_polygon') onFootprintShapeChange('rectangular');
  if (form.stage_shape === 'custom_polygon') onStageShapeChange('rectangular');
}

function payload() {
  return {
    ...form,
    name: form.name.trim(),
    venue_width_cm: Number(form.venue_width_cm) || 0,
    venue_height_cm: Number(form.venue_height_cm) || 0,
    stage_x_cm: Number(form.stage_x_cm) || 0,
    stage_y_cm: Number(form.stage_y_cm) || 0,
    stage_width_cm: Number(form.stage_width_cm) || 0,
    stage_height_cm: Number(form.stage_height_cm) || 0,
    stage_deck_height_cm: Number(form.stage_deck_height_cm) || 0,
    ceiling_height_cm: Number(form.ceiling_height_cm) || 0,
    stage_stairs: form.stage_stairs
      .filter((st) => Number(st.w) > 0 && Number(st.h) > 0)
      .map((st) => ({
        id: st.id,
        x: Number(st.x) || 0,
        y: Number(st.y) || 0,
        w: Number(st.w),
        h: Number(st.h),
        steps: Math.min(20, Math.max(1, Math.floor(Number(st.steps) || 1))),
        dir: st.dir || 'front',
      })),
    footprint_shape: form.footprint_shape || 'rectangular',
    stage_shape: form.stage_shape || 'proscenium',
    footprint_polygon: form.footprint_shape === 'custom_polygon' ? form.footprint_polygon || [] : [],
    stage_polygon: form.stage_shape === 'custom_polygon' ? form.stage_polygon || [] : [],
    surfaces: forSave(form.surfaces),
    has_walls: form.has_walls !== false,
    // only the sides the outline has (a removed corner drops its side); a custom side keeps its
    // number, a preset sends none so the API fills the preset's
    wall_sides: form.wall_sides
      .slice(0, wallList(surfaceSource.value).reduce((n, w) => Math.max(n, w.index + 1), 0))
      .map((w) => (w?.material === 'custom' ? { material: 'custom', absorption: Number(w.absorption) || 0 } : { material: w?.material || DEFAULT_WALL_MATERIAL })),
  };
}

async function save() {
  // a footprint / stage still being drawn ends here (put back if it has fewer than 3 corners)
  stopOtherDrawing(null);
  // an outline still being drawn is not a surface yet (the API would refuse the whole list)
  if (form.surfaces.some((x) => x.polygon.length < 3)) {
    $q.notify({ type: 'warning', message: t('venues.surfaces.unfinished') });
    return;
  }
  drawingSurface.value = null;
  saving.value = true;
  try {
    if (editingId.value) {
      editingVenue.value = await venues.updateVenue(editingId.value, payload());
    } else {
      const created = await venues.createVenue(payload());
      editingId.value = created.id;
      editingVenue.value = created;
    }
    dialog.value = false;
  } catch (err) {
    // a 422 is a list of { msg }; apiErrorText reads it (an overlap names the two surfaces)
    $q.notify({ type: 'negative', message: apiErrorText(err, t('app.actions.saveFailed')) });
  } finally {
    saving.value = false;
  }
}

async function onFloorPlanPicked(file) {
  if (!file) {
    form.background_image_url = '';
    return;
  }
  uploading.value = true;
  try {
    const body = new FormData();
    body.append('file', file);
    const { data } = await api.post('/uploads', body, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    form.background_image_url = data.url;
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('common.errorOccurred') });
  } finally {
    uploading.value = false;
  }
}

async function propagate(scope) {
  if (!editingId.value) return;
  confirm({
    title: t('venues.propagateTitle'),
    message: t('venues.propagateConfirm'),
  }).onOk(async () => {
    propagating.value = true;
    try {
      await venues.updateVenue(editingId.value, payload());
      const result = await venues.propagateVenue(editingId.value, scope);
      editingVenue.value = venues.venues.find((v) => v.id === editingId.value) || editingVenue.value;
      propagateConflicts.value = result.conflicts || [];
      $q.notify({
        type: propagateConflicts.value.length ? 'warning' : 'positive',
        message: t('venues.propagated', { count: result.updated }),
      });
    } catch (err) {
      $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('common.errorOccurred') });
    } finally {
      propagating.value = false;
    }
  });
}

function confirmDelete(v) {
  confirm({
    title: t('venues.deleteTitle'),
    message: t('venues.deleteConfirm', { name: v.name }),
    danger: true,
  }).onOk(async () => {
    try {
      await venues.deleteVenue(v.id);
    } catch (err) {
      $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('common.deleteFailed') });
    }
  });
}

onMounted(() => {
  venues.fetchVenues();
});
</script>
