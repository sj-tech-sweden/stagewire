<template>
  <!-- The venue's walls (#269): they stand on the footprint's outline from the floor up to the roof
       and are not drawn, so all there is to set is whether there are any (an open-air site has
       none) and what each side is made of. The level map's reflections use them (api
       audio/acoustic_field.py); the 3D view starts with them shown or hidden to match. -->
  <div
    class="q-mt-md"
    data-testid="venue-walls"
  >
    <div class="row items-center">
      <div class="text-subtitle2 col">
        {{ t('venues.walls.title') }}
      </div>
      <q-toggle
        :model-value="hasWalls"
        dense
        :label="t('venues.walls.hasWalls')"
        data-testid="venue-has-walls"
        @update:model-value="(v) => emit('update:hasWalls', v)"
      />
    </div>
    <div class="text-caption text-grey-6">
      {{ hasWalls ? t('venues.walls.hint') : t('venues.walls.openAir') }}
    </div>
    <q-list
      v-if="hasWalls"
      dense
      separator
      class="q-mt-xs"
    >
      <q-item
        v-for="w in sides"
        :key="w.index"
        data-testid="venue-wall"
        :data-index="w.index"
        :data-side="w.side"
      >
        <!-- label above the controls, so a custom side's two fields fit a phone too -->
        <q-item-section>
          <q-item-label>
            {{ t(`venues.walls.side.${w.side}`) }} · {{ (w.lengthCm / 100).toFixed(1) }} m
            <span class="text-caption text-grey-6">({{ t('venues.walls.number', { n: w.index + 1 }) }})</span>
          </q-item-label>
          <div class="row q-col-gutter-xs no-wrap items-center q-mt-xs">
            <q-select
              :model-value="materialOf(w)"
              :options="materialOptions"
              emit-value
              map-options
              dense
              outlined
              options-dense
              class="col"
              :label="t('venues.surfaces.material')"
              data-testid="venue-wall-material"
              @update:model-value="(m) => setSide(w.index, m === 'custom' ? { material: 'custom', absorption: absorptionOf(w) } : { material: m })"
            />
            <q-input
              v-if="materialOf(w) === 'custom'"
              :model-value="absorptionOf(w)"
              type="number"
              min="0"
              max="1"
              step="0.01"
              dense
              outlined
              style="width: 110px"
              :label="t('venues.surfaces.absorption')"
              data-testid="venue-wall-absorption"
              @change="(v) => setSide(w.index, { material: 'custom', absorption: Math.min(1, Math.max(0, Number(v) || 0)) })"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { DEFAULT_WALL_MATERIAL, wallList } from '@/utils/surfaces';

const props = defineProps({
  hasWalls: { type: Boolean, default: true },
  // one {material, absorption} per outline edge, in outline order (what is saved)
  wallSides: { type: Array, default: () => [] },
  // the venue's flat fields (utils/surfaces sourceOf), for the outline the walls stand on
  source: { type: Object, required: true },
});
const emit = defineEmits(['update:hasWalls', 'update:wallSides']);
const { t } = useI18n();

const sides = computed(() => wallList({ ...props.source, wallSides: props.wallSides }));

// the same presets as the roofs and floors (GET /surface-materials), those offered for walls
const materials = ref([]);
onMounted(async () => {
  try {
    materials.value = (await api.get('/surface-materials')).data;
  } catch {
    materials.value = [];
  }
});
const materialOptions = computed(() => [
  ...materials.value
    .filter((m) => m.kinds.includes('wall'))
    .map((m) => ({ value: m.key, label: `${t(`venues.surfaces.materials.${m.key}`)} (${m.absorption})` })),
  { value: 'custom', label: t('venues.surfaces.materials.custom') },
]);
const materialOf = (w) => w.stored?.material || DEFAULT_WALL_MATERIAL;
const absorptionOf = (w) =>
  w.stored?.absorption ?? materials.value.find((m) => m.key === materialOf(w))?.absorption ?? 0.05;

// Writes one side, keeping the list aligned with the outline: earlier sides with no entry get the
// default material, so the index of each entry stays the index of its edge.
function setSide(index, side) {
  const next = [...props.wallSides];
  for (let i = 0; i < index; i += 1) next[i] = next[i] || { material: DEFAULT_WALL_MATERIAL };
  next[index] = side;
  emit('update:wallSides', next);
}
</script>
