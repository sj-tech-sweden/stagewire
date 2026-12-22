<template>
  <div
    v-if="device?.kind === 'rigging_point'"
    class="q-mb-sm"
    data-testid="rigging-inspector"
  >
    <div class="row q-col-gutter-sm q-mb-sm">
      <CalcInput
        :model-value="device.attributes?.trim_height_cm ?? null"
        class="col-6"
        outlined
        clearable
        :label="t('workspace.trimHeight')"
        data-testid="rigging-inspector-trim"
        @update:model-value="(v) => save({ attributes: { trim_height_cm: v } })"
      />
      <CalcInput
        :model-value="device.attributes?.weight_capacity_kg ?? null"
        class="col-6"
        outlined
        clearable
        :label="t('workspace.capacity')"
        data-testid="rigging-inspector-capacity"
        @update:model-value="(v) => save({ attributes: { weight_capacity_kg: v } })"
      />
    </div>
    <div
      v-if="evaluated"
      class="text-caption q-mb-sm"
      data-testid="rigging-inspector-load"
    >
      {{ t('workspace.loadKg') }}:
      <q-badge
        :style="{ background: RIGGING_STATUS_COLOR[status] }"
        :label="loadText(evaluated.load_kg, capacity)"
      />
    </div>
    <!-- the shape on the plot (a page with a plot provides RIGGING_PLOT; a venue's base rig has
         none, so this part is not shown there) -->
    <template v-if="plot">
      <div
        class="text-caption text-grey-6"
        data-testid="rigging-inspector-shape"
      >
        {{ t(shape ? (shape.kind === 'line' ? 'rigging.plotShapeLine' : 'rigging.plotShapePoint') : 'rigging.plotShapeNone') }}
      </div>
      <div class="row q-gutter-xs q-mb-sm">
        <q-btn
          flat
          dense
          no-caps
          size="sm"
          icon="linear_scale"
          data-edit
          :label="t(shape?.kind === 'line' ? 'rigging.redraw' : 'rigging.drawTruss')"
          data-testid="rigging-inspector-draw-truss"
          @click="plot.start(device.id, 'line')"
        />
        <q-btn
          flat
          dense
          no-caps
          size="sm"
          icon="adjust"
          data-edit
          :label="t(shape?.kind === 'point' ? 'rigging.redraw' : 'rigging.drawPoint')"
          data-testid="rigging-inspector-draw-point"
          @click="plot.start(device.id, 'point')"
        />
        <q-btn
          v-if="shape"
          flat
          dense
          no-caps
          size="sm"
          color="negative"
          icon="layers_clear"
          data-edit
          :label="t('rigging.removeFromPlot')"
          data-testid="rigging-inspector-remove-shape"
          @click="plot.remove(device.id)"
        />
      </div>
      <!-- what hangs here; one not on the plot is listed and stays where it is (nothing is placed
           for the user, #383). Tapping a placed one selects it. -->
      <div class="text-caption text-weight-medium">
        {{ t('rigging.hungLoads') }}
      </div>
      <div
        v-if="!hung.length"
        class="text-caption text-grey-6 q-mb-sm"
      >
        {{ t('rigging.noHungLoads') }}
      </div>
      <q-list
        v-else
        dense
        class="q-mb-sm"
        data-testid="rigging-inspector-hung"
      >
        <q-item
          v-for="load in hung"
          :key="load.id"
          :clickable="load.placed"
          data-testid="rigging-hung-load"
          @click="load.placed && emit('select', load.id)"
        >
          <q-item-section>{{ load.label }}</q-item-section>
          <q-item-section
            v-if="!load.placed"
            side
            class="text-caption text-grey-6"
            data-testid="rigging-hung-unplaced"
          >
            {{ t('rigging.hungNotPlaced') }}
          </q-item-section>
        </q-item>
      </q-list>
    </template>
  </div>
</template>

<script setup>
// The inspector's section for a rigging point (#383): its trim and capacity (the same attributes
// the Rigging & power tab edits), its load against the capacity, its shape on the stage plot and
// what hangs on it. The load comes from the page's rigging summary through RIGGING_PLOT.
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';
import CalcInput from '@/components/CalcInput.vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';
import { RIGGING_PLOT } from '@/composables/usePlotRigging';
import { RIGGING_STATUS_COLOR, loadText, riggingStatus, shapeOf } from '@/utils/plotRigging';

const { t } = useI18n();
const { device, emit, save } = inject(DEVICE_INSPECTOR);
const plot = inject(RIGGING_PLOT, null);

const shape = computed(() => shapeOf(device.value));
const capacity = computed(() => Number(device.value?.attributes?.weight_capacity_kg) || null);
const evaluated = computed(() => plot?.summary.value?.points?.find((p) => p.id === device.value?.id) || null);
const status = computed(() => riggingStatus(evaluated.value?.load_kg ?? 0, capacity.value));
const hung = computed(() => plot?.overlay.value.hung.get(device.value?.id) || []);
</script>
