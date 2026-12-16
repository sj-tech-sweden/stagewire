<template>
  <q-dialog
    :model-value="modelValue"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @show="load"
  >
    <q-card
      style="width: 460px; max-width: 95vw"
      data-testid="polygon-points-dialog"
    >
      <q-card-section class="text-h6">
        {{ title }}
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div class="text-caption text-grey q-mb-sm">
          {{ hint || t('stagePlot.pointsHint') }}
        </div>
        <div
          v-for="(pt, i) in rows"
          :key="pt.key"
          class="row items-center q-col-gutter-xs q-mb-xs"
          data-testid="polygon-point-row"
        >
          <div class="col-auto text-grey-6 point-index">
            {{ i + 1 }}
          </div>
          <CalcInput
            v-model="pt.x"
            outlined
            class="col"
            :label="t('stagePlot.pointX')"
          />
          <CalcInput
            v-model="pt.y"
            outlined
            class="col"
            :label="t('stagePlot.pointY')"
          />
          <div class="col-auto text-caption text-grey point-len">
            {{ lengthTo(i) }}
          </div>
          <q-btn
            flat
            dense
            round
            icon="delete"
            data-edit
            color="negative"
            :aria-label="t('stagePlot.removePoint')"
            @click="rows.splice(i, 1)"
          />
        </div>
        <q-btn
          dense
          no-caps
          outline
          icon="add"
          data-edit
          :label="t('stagePlot.addPoint')"
          data-testid="polygon-add-point"
          @click="addPoint"
        />
        <div
          v-if="rows.length >= 3"
          class="text-caption text-grey q-mt-sm"
          data-testid="polygon-area"
        >
          {{ t('stagePlot.pointsArea', { area: (polygonArea(points()) / 10000).toFixed(1) }) }}
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="t('app.actions.cancel')"
          @click="emit('update:modelValue', false)"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :label="t('app.actions.save')"
          :disable="rows.length !== 0 && rows.length < 3"
          data-testid="polygon-save"
          :action="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
// Edits a polygon (the audience area) as a list of [x, y] corners in cm, for when dragging is not
// accurate enough: you type the measured coordinates. Each row also shows the length of the edge
// that runs from that corner to the next, so the shape can be checked against a tape measure.
// Saving with no corners clears the polygon; one or two corners cannot be saved (needs 3+).
import { nextTick, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import CalcInput from '@/components/CalcInput.vue';
import { polygonArea } from '@/utils/plotFrame';
import { formatLength } from '@/utils/plotMeasure';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
  // overrides the default explanation (e.g. when the corners are relative to the stage)
  hint: { type: String, default: '' },
  // the polygon as [[x, y], ...]
  polygon: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue', 'save']);
const { t } = useI18n({ useScope: 'global' });

let seq = 0;
const rows = ref([]);
const newRow = (x = 0, y = 0) => ({ key: seq++, x, y });

function load() {
  rows.value = props.polygon.map(([x, y]) => newRow(x, y));
}
function addPoint() {
  // start the new corner just beyond the last one so it is visible and easy to adjust
  const last = rows.value[rows.value.length - 1];
  rows.value.push(last ? newRow(Number(last.x) + 100, Number(last.y)) : newRow());
}
const points = () => rows.value.map((r) => [Number(r.x) || 0, Number(r.y) || 0]);
function lengthTo(i) {
  if (rows.value.length < 2) return '';
  const a = rows.value[i];
  const b = rows.value[(i + 1) % rows.value.length];
  return formatLength(Math.hypot((Number(b.x) || 0) - (Number(a.x) || 0), (Number(b.y) || 0) - (Number(a.y) || 0)));
}
// A field still focused may hold a typed value CalcInput has not committed yet (it commits as focus
// leaves); blur it first so the corners saved are the ones on screen, whatever triggered the save.
async function save() {
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  await nextTick();
  emit('save', points());
  emit('update:modelValue', false);
}
</script>

<style scoped>
.point-index {
  width: 20px;
}
.point-len {
  min-width: 52px;
  text-align: right;
}
</style>
