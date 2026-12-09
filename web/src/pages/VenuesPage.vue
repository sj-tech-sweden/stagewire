<template>
  <q-page padding>
    <div class="row items-center q-mb-md">
      <div class="text-h6 col">
        {{ t('venues.title') }}
      </div>
      <q-btn
        color="primary"
        icon="add"
        :label="t('venues.newVenue')"
        @click="openCreate"
      />
    </div>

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
          <VenueGeometryCanvas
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
            @change="onGeometryChange"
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
              <q-input
                v-model.number="form.venue_width_cm"
                type="number"
                :label="t('venues.venueWidth')"
                dense
                class="col"
              />
              <q-input
                v-model.number="form.venue_height_cm"
                type="number"
                :label="t('venues.venueHeight')"
                dense
                class="col"
              />
            </div>
          </template>

          <div class="text-subtitle2">
            {{ t('venues.stageSection') }}
          </div>
          <div class="row q-gutter-sm">
            <q-input
              v-model.number="form.stage_x_cm"
              type="number"
              :label="t('venues.stageX')"
              dense
              class="col"
            />
            <q-input
              v-model.number="form.stage_y_cm"
              type="number"
              :label="t('venues.stageY')"
              dense
              class="col"
            />
          </div>
          <template v-if="form.stage_shape !== 'custom_polygon'">
            <div class="row q-gutter-sm">
              <q-input
                v-model.number="form.stage_width_cm"
                type="number"
                :label="t('venues.stageWidth')"
                dense
                class="col"
              />
              <q-input
                v-model.number="form.stage_height_cm"
                type="number"
                :label="t('venues.stageHeight')"
                dense
                class="col"
              />
            </div>
          </template>

          <q-input
            v-model.number="form.ceiling_height_cm"
            type="number"
            min="0"
            :label="t('venues.ceilingHeight')"
            :hint="t('venues.ceilingHeightHint')"
            dense
            data-test="ceiling-height"
          />
          <div class="text-subtitle2">
            {{ t('venues.stairsSection') }}
          </div>
          <q-input
            v-model.number="form.stage_deck_height_cm"
            type="number"
            min="0"
            :label="t('venues.deckHeight')"
            dense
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
              <CalcInput
                v-model="stair.x"
                class="col-6 col-sm-3"
                :label="t('venues.stairX')"
              />
              <CalcInput
                v-model="stair.y"
                class="col-6 col-sm-3"
                :label="t('venues.stairY')"
              />
              <CalcInput
                v-model="stair.w"
                class="col-6 col-sm-3"
                :label="t('venues.stairWidth')"
              />
              <CalcInput
                v-model="stair.h"
                class="col-6 col-sm-3"
                :label="t('venues.stairLength')"
              />
              <q-input
                v-model.number="stair.steps"
                type="number"
                min="1"
                max="20"
                dense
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
import { api } from '@/boot/api';
import { getApiBaseUrl } from '@/utils/runtime-config';
import { frameFromVenue, polygonBounds, stageAreas } from '@/utils/plotFrame';
import { useVenuesStore } from '@/stores/venues';
import VenueGeometryCanvas from '@/components/VenueGeometryCanvas.vue';
import CalcInput from '@/components/CalcInput.vue';
import PolygonPointsDialog from '@/components/PolygonPointsDialog.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { formatDateTime } from '@/utils/datetime';

const { t } = useI18n({ useScope: 'global' });
const $q = useQuasar();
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
  background_image_url: '',
};
const form = reactive({ ...EMPTY });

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
  Object.assign(form, EMPTY);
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
    background_image_url: v.background_image_url || '',
  });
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
function onDrawFootprint() {
  drawFootprint.value = !drawFootprint.value;
  if (drawFootprint.value) drawStage.value = false;
  if (form.footprint_shape !== 'custom_polygon') onFootprintShapeChange('custom_polygon');
}

function onDrawStage() {
  drawStage.value = !drawStage.value;
  if (drawStage.value) drawFootprint.value = false;
  if (form.stage_shape !== 'custom_polygon') onStageShapeChange('custom_polygon');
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
  };
}

async function save() {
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
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('app.actions.saveFailed') });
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
  $q.dialog({
    title: t('venues.propagateTitle'),
    message: t('venues.propagateConfirm'),
    cancel: true,
    persistent: true,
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
  $q.dialog({
    title: t('venues.deleteTitle'),
    message: t('venues.deleteConfirm', { name: v.name }),
    cancel: true,
    persistent: true,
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
