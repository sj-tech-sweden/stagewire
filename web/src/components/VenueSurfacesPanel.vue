<template>
  <div data-testid="surfaces-panel">
    <div class="row items-center q-gutter-sm">
      <div class="text-subtitle2">
        {{ t('venues.surfaces.title') }}
      </div>
      <q-space />
      <template v-if="stored">
        <q-btn-dropdown
          dense
          no-caps
          outline
          color="primary"
          icon="add"
          data-edit
          :label="t('venues.surfaces.add')"
          data-testid="surfaces-add"
        >
          <q-list dense>
            <q-item
              v-for="preset in PRESETS"
              :key="preset.key"
              v-close-popup
              clickable
              :data-testid="`surfaces-preset-${preset.key}`"
              @click="applyPreset(preset)"
            >
              <q-item-section avatar>
                <q-icon :name="preset.icon" />
              </q-item-section>
              <q-item-section>{{ t(`venues.surfaces.presets.${preset.key}`) }}</q-item-section>
            </q-item>
            <q-separator />
            <q-item
              v-close-popup
              clickable
              data-testid="surfaces-draw-floor"
              @click="startDrawing('floor')"
            >
              <q-item-section avatar>
                <q-icon name="draw" />
              </q-item-section>
              <q-item-section>{{ t('venues.surfaces.drawFloor') }}</q-item-section>
            </q-item>
            <q-item
              v-close-popup
              clickable
              data-testid="surfaces-draw-roof"
              @click="startDrawing('roof')"
            >
              <q-item-section avatar>
                <q-icon name="draw" />
              </q-item-section>
              <q-item-section>{{ t('venues.surfaces.drawRoof') }}</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn
          dense
          flat
          no-caps
          color="grey-7"
          icon="restart_alt"
          :label="t('venues.surfaces.backToDerived')"
          data-testid="surfaces-reset"
          @click="confirmReset"
        />
      </template>
    </div>

    <!-- Nothing drawn: the surfaces are worked out from the fields above. -->
    <div
      v-if="!stored"
      class="q-mt-xs"
    >
      <div class="text-caption text-grey-6">
        {{ t('venues.surfaces.derivedHint') }}
      </div>
      <div class="row q-gutter-xs q-my-xs">
        <q-chip
          v-for="s in effective"
          :key="s.id"
          dense
          :icon="s.kind === 'roof' ? 'roofing' : 'layers'"
          data-testid="surfaces-derived-chip"
        >
          {{ s.name }} · {{ heightText(s) }}
        </q-chip>
      </div>
      <q-btn
        dense
        no-caps
        outline
        color="primary"
        icon="edit"
        :label="t('venues.surfaces.start')"
        data-testid="surfaces-start"
        @click="emit('update:modelValue', storedFromDerived(source))"
      />
    </div>

    <template v-else>
      <q-banner
        v-if="drawingId"
        dense
        class="bg-primary text-white q-my-xs"
        data-testid="surfaces-drawing"
      >
        {{ t('venues.surfaces.drawingHint', { n: drawingCorners }) }}
        <template #action>
          <q-btn
            flat
            dense
            no-caps
            :label="t('venues.surfaces.doneDrawing')"
            data-testid="surfaces-done-drawing"
            @click="stopDrawing"
          />
        </template>
      </q-banner>
      <q-card
        v-for="s in modelValue"
        :key="s.id"
        flat
        bordered
        class="q-pa-sm q-mt-xs surface-card"
        :class="{ 'surface-selected': s.id === selected }"
        data-testid="surface-row"
        :data-surface-id="s.id"
        @click="emit('update:selected', s.id)"
      >
        <div class="row q-col-gutter-xs items-center">
          <div class="col-12 col-sm-3 row items-center no-wrap">
            <q-icon
              :name="s.kind === 'roof' ? 'roofing' : 'layers'"
              class="q-mr-xs"
              :color="s.kind === 'roof' ? 'orange' : 'blue'"
            />
            <q-input
              :model-value="s.name"
              dense
              borderless
              class="col"
              :aria-label="t('venues.surfaces.name')"
              data-testid="surface-name"
              @update:model-value="(name) => patch(s, { name })"
            />
          </div>
          <NumberField
            :model-value="Math.round(centreHeight(s))"
            cm
            class="col-6 col-sm-2"
            :label="heightLabel(s)"
            suffix="cm"
            :disable="s.polygon.length < 3"
            data-testid="surface-height"
            @update:model-value="(v) => setHeight(s, v)"
          />
          <q-select
            :model-value="s.material"
            :options="materialOptions(s.kind)"
            emit-value
            map-options
            dense
            outlined
            class="col-6 col-sm-3"
            :label="t('venues.surfaces.material')"
            data-testid="surface-material"
            @update:model-value="(material) => setMaterial(s, material)"
          />
          <NumberField
            v-if="s.material === 'custom'"
            :model-value="s.absorption"
            nullable
            :step="0.01"
            :min="0"
            :max="1"
            class="col-6 col-sm-2"
            :label="t('venues.surfaces.absorption')"
            data-testid="surface-absorption"
            @update:model-value="(v) => patch(s, { absorption: v })"
          />
          <div
            v-else
            class="col-6 col-sm-2 text-caption text-grey-6"
          >
            {{ t('venues.surfaces.absorptionValue', { a: absorptionOf(s) }) }}
          </div>
          <q-toggle
            v-if="s.kind === 'floor'"
            :model-value="s.solid_below"
            dense
            class="col-auto"
            :label="t('venues.surfaces.solidBelow')"
            data-testid="surface-solid"
            @update:model-value="(v) => patch(s, { solid_below: v })"
          >
            <q-tooltip>{{ t('venues.surfaces.solidBelowHint') }}</q-tooltip>
          </q-toggle>
          <q-space />
          <q-btn
            flat
            dense
            round
            icon="pin_drop"
            :aria-label="t('venues.surfaces.corners')"
            data-testid="surface-corners"
            @click.stop="emit('edit-corners', s.id)"
          >
            <q-tooltip>{{ t('venues.surfaces.corners') }}</q-tooltip>
          </q-btn>
          <q-btn
            flat
            dense
            round
            color="negative"
            icon="delete"
            data-edit
            :aria-label="t('venues.surfaces.remove')"
            :disable="isLastFloor(s)"
            data-testid="surface-remove"
            @click.stop="remove(s)"
          >
            <q-tooltip v-if="isLastFloor(s)">
              {{ t('venues.surfaces.keepFloor') }}
            </q-tooltip>
          </q-btn>
        </div>
      </q-card>
      <div
        v-if="stairs.length"
        class="text-caption text-grey-6 q-mt-xs"
      >
        {{ t('venues.surfaces.stairsNote', { n: stairs.length }) }}
      </div>
    </template>
  </div>
</template>

<script setup>
// The list half of the surfaces editor (#269) in the venue dialog: what the venue's roofs and floors
// are, their material and absorption, and the presets. The outlines are shaped on the plan canvas
// (VenueGeometryCanvas) and the heights in the section view (SurfaceSectionCanvas); this panel owns
// the list (v-model, the venue form's `surfaces`), which one is selected and which is being drawn.
//
// While the list is empty the venue's surfaces are derived from the footprint, ceiling and deck
// fields (the API does the same), shown as chips; "Edit roofs and floors" turns them into a stored
// list with the same ids, so plot items already standing on the deck keep their level.
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useConfirm } from '@/composables/useConfirm';
import { api } from '@/boot/api';
import {
  PRESETS,
  centroid,
  effectiveSurfaces,
  heightOn,
  newDrawn,
  raise,
  storedFromDerived,
} from '@/utils/surfaces';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  // the venue's flat fields (utils/surfaces.sourceOf), for the derived surfaces and the presets
  source: { type: Object, required: true },
  selected: { type: String, default: null },
  // the id of the surface being drawn on the plan (corners added by clicking), or null
  drawingId: { type: String, default: null },
});
// edit-corners: open the typed-in corner dialog for that surface (the page owns the dialog)
const emit = defineEmits(['update:modelValue', 'update:selected', 'update:drawingId', 'edit-corners']);

const { t } = useI18n({ useScope: 'global' });
const confirm = useConfirm();

const stored = computed(() => props.modelValue.length > 0);
const effective = computed(() => effectiveSurfaces(props.source));
const stairs = computed(() => effective.value.filter((s) => s.id.startsWith('stair:')));
const drawingCorners = computed(
  () => props.modelValue.find((s) => s.id === props.drawingId)?.polygon.length || 0,
);

// The absorption presets come from the API (GET /surface-materials) so there is one list; the
// names are translated here by key.
const materials = ref([]);
onMounted(async () => {
  try {
    materials.value = (await api.get('/surface-materials')).data;
  } catch {
    materials.value = [];
  }
});
const materialOptions = (kind) => [
  ...materials.value
    .filter((m) => m.kinds.includes(kind))
    .map((m) => ({ value: m.key, label: `${t(`venues.surfaces.materials.${m.key}`)} (${m.absorption})` })),
  { value: 'custom', label: t('venues.surfaces.materials.custom') },
];
const absorptionOf = (s) =>
  s.material === 'custom' ? s.absorption : materials.value.find((m) => m.key === s.material)?.absorption ?? '–';

const centreHeight = (s) => (s.polygon.length >= 3 ? heightOn(s, ...centroid(s.polygon)) : Number(s.draft_z) || 0);
function heightText(s) {
  const zs = s.heights_cm.map(Number);
  const lo = Math.min(...zs);
  const hi = Math.max(...zs);
  const m = (z) => (z / 100).toFixed(1);
  return hi - lo < 1 ? `${m(lo)} m` : `${m(lo)}–${m(hi)} m`;
}
// a sloped surface's field sets its height at the middle (the slope moves with it)
const heightLabel = (s) => {
  const zs = s.heights_cm.map(Number);
  return zs.length && Math.max(...zs) - Math.min(...zs) >= 1
    ? t('venues.surfaces.heightMiddle')
    : t('venues.surfaces.height');
};

function replace(id, next) {
  emit('update:modelValue', props.modelValue.map((s) => (s.id === id ? next : s)));
}
const patch = (s, partial) => replace(s.id, { ...s, ...partial });

// Set on change (blur / Enter), not per keystroke: each edit raises the whole plane, and typing
// "400" must not first move it to 4 and 40. QInput may hand over the value or the native event.
function setHeight(s, value) {
  if (value === '' || value == null) return;
  const z = Number(value);
  if (!Number.isFinite(z)) return;
  patch(s, { heights_cm: raise(s, z - centreHeight(s)) });
}

// a custom material keeps the last coefficient as its starting number
function setMaterial(s, material) {
  if (material !== 'custom') {
    patch(s, { material, absorption: null }); // the preset's coefficient (forSave sends none)
    return;
  }
  const last = absorptionOf(s);
  patch(s, { material, absorption: typeof last === 'number' ? last : 0.1 });
}

// Stored surfaces replace the derived ground, so the last finished floor cannot go: the API refuses
// a list without one (audio/surfaces.py check_surfaces), and nothing would have a level.
function isLastFloor(s) {
  const done = (x) => x.kind === 'floor' && x.polygon.length >= 3;
  return done(s) && props.modelValue.filter(done).length === 1;
}

function remove(s) {
  if (s.id === props.drawingId) emit('update:drawingId', null);
  if (s.id === props.selected) emit('update:selected', null);
  emit('update:modelValue', props.modelValue.filter((x) => x.id !== s.id));
}

function applyPreset(preset) {
  const before = new Set(props.modelValue.map((s) => s.id));
  const next = preset.apply(props.modelValue, props.source);
  emit('update:modelValue', next);
  const added = next.find((s) => !before.has(s.id)) || next.at(-1);
  if (added) emit('update:selected', added.id);
}

function startDrawing(kind) {
  const roof = effective.value.find((s) => s.kind === 'roof');
  const z = kind === 'roof' ? (roof ? Math.round(centreHeight(roof)) : 600) : 300;
  const surface = newDrawn(props.modelValue, kind, z);
  emit('update:modelValue', [...props.modelValue, surface]);
  emit('update:selected', surface.id);
  emit('update:drawingId', surface.id);
}

// Fewer than 3 corners is not an outline yet: finishing drops it rather than saving a 422.
function stopDrawing() {
  const s = props.modelValue.find((x) => x.id === props.drawingId);
  emit('update:drawingId', null);
  if (s && s.polygon.length < 3) remove(s);
}

function confirmReset() {
  confirm({
    title: t('venues.surfaces.backToDerived'),
    message: t('venues.surfaces.backToDerivedConfirm'),
    okLabel: t('venues.surfaces.backToDerived'),
    danger: true,
  }).onOk(() => {
    emit('update:drawingId', null);
    emit('update:selected', null);
    emit('update:modelValue', []);
  });
}
</script>

<style scoped>
.surface-card {
  cursor: pointer;
}
.surface-selected {
  border-color: var(--q-primary);
  box-shadow: inset 3px 0 0 var(--q-primary);
}
</style>
