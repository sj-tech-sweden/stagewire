<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      class="column no-wrap"
      style="width: 760px; max-width: 100vw; min-height: 60vh"
      data-testid="acoustics-dialog"
    >
      <q-card-section class="row items-center q-pb-none">
        <div class="text-h6 col">
          {{ t('acoustics.title') }}
        </div>
        <q-btn
          v-close-popup
          flat
          round
          dense
          icon="close"
          :aria-label="t('app.actions.close')"
          data-testid="acoustics-close"
        />
      </q-card-section>

      <q-card-section class="scroll col">
        <q-banner
          dense
          rounded
          class="bg-grey-9 q-mb-md text-caption"
        >
          {{ t('acoustics.disclaimer') }}
        </q-banner>

        <!-- The level map: its two inputs and what it came out as -->
        <div class="text-subtitle1">
          {{ t('acoustics.levelTitle') }}
        </div>
        <div class="row q-col-gutter-sm q-mt-none">
          <q-input
            :model-value="earCm"
            class="col-6"
            dense
            outlined
            type="number"
            min="0"
            :label="t('acoustics.earHeight')"
            data-testid="acoustics-ear"
            @change="(v) => emit('update:earCm', Number(v) || 0)"
          />
          <q-input
            :model-value="minSpl"
            class="col-6"
            dense
            outlined
            type="number"
            min="0"
            :label="t('acoustics.targetSpl')"
            data-testid="acoustics-target"
            @change="(v) => emit('update:minSpl', Number(v) || 0)"
          />
        </div>
        <div class="row items-center q-mt-xs">
          <!-- reflections off the roofs and floors (#269, phase 3); a view option, not saved -->
          <q-toggle
            :model-value="reflections"
            dense
            :label="t('acoustics.reflections')"
            data-testid="acoustics-reflections"
            @update:model-value="(v) => emit('update:reflections', v)"
          />
          <q-space />
          <span
            class="text-caption text-grey-5"
            data-testid="acoustics-level"
          >
            {{ level ? t('acoustics.onLevel', { name: levelName || level }) : t('acoustics.onLowest') }}
          </span>
        </div>
        <div
          v-if="coverage?.speaker_count"
          class="q-mt-sm text-body2"
          data-testid="acoustics-level-summary"
        >
          {{ t('acoustics.levelSummary', {
            avg: coverage.avg_db, min: coverage.min_db, max: coverage.max_db,
            spread: coverage.spread_db, pct: coverage.covered_pct, target: minSpl,
          }) }}
          <div
            v-if="coverage.assumed_count"
            class="text-warning"
          >
            {{ t('acoustics.assumed', { n: coverage.assumed_count }) }}
          </div>
          <div class="text-caption text-grey-5">
            {{ coverage.audience_only ? t('acoustics.overAudience') : t('acoustics.overVenue') }}
          </div>
        </div>
        <div
          v-else
          class="q-mt-sm text-grey-5"
        >
          {{ t('acoustics.noSpeakers') }}
        </div>

        <q-separator class="q-my-md" />

        <!-- Room modes -->
        <div class="text-subtitle1">
          {{ t('acoustics.modesTitle') }}
        </div>
        <div
          v-if="modes?.room?.missing?.includes('venue_size')"
          class="text-grey-5"
          data-testid="acoustics-missing-size"
        >
          {{ t('acoustics.missingSize') }}
        </div>
        <template v-else>
          <div
            v-if="modes?.room?.missing?.includes('ceiling_height')"
            class="q-mb-sm"
            data-testid="acoustics-missing-ceiling"
          >
            <div class="text-grey-5 q-mb-xs">
              {{ t('acoustics.missingCeiling') }}
            </div>
            <div class="row q-col-gutter-sm items-center">
              <q-input
                v-model.number="ceilingDraft"
                class="col"
                dense
                outlined
                type="number"
                min="0"
                :label="t('acoustics.ceilingHeight')"
                data-testid="acoustics-ceiling"
              />
              <div class="col-auto">
                <q-btn
                  color="primary"
                  no-caps
                  :disable="!(ceilingDraft > 0)"
                  :loading="savingCeiling"
                  :label="t('common.save')"
                  data-testid="acoustics-ceiling-save"
                  @click="saveCeiling"
                />
              </div>
            </div>
          </div>
          <div
            v-else-if="modes?.status === 'computing'"
            class="row items-center q-gutter-sm text-grey-5"
            data-testid="acoustics-computing"
          >
            <q-spinner size="20px" />
            <span>{{ t('acoustics.computing') }}</span>
          </div>
          <div
            v-else-if="modes?.status === 'failed'"
            class="text-warning"
            data-testid="acoustics-failed"
          >
            {{ t('acoustics.solveFailed') }}
          </div>
          <template v-else-if="modes">
            <div class="row items-center q-gutter-sm q-mb-sm">
              <span
                v-if="modes.room.solver === 'numeric'"
                class="text-body2"
                data-testid="acoustics-numeric"
              >
                {{ t('acoustics.roomShape', {
                  l: (modes.room.length_cm / 100).toFixed(1),
                  w: (modes.room.width_cm / 100).toFixed(1),
                  h: (modes.room.height_cm / 100).toFixed(1),
                }) }}
              </span>
              <span
                v-else
                class="text-body2"
              >
                {{ t('acoustics.roomSize', {
                  l: (modes.room.length_cm / 100).toFixed(1),
                  w: (modes.room.width_cm / 100).toFixed(1),
                  h: (modes.room.height_cm / 100).toFixed(1),
                }) }}
              </span>
              <q-btn-toggle
                v-model="maxHz"
                dense
                no-caps
                toggle-color="primary"
                :options="[{ label: '100 Hz', value: 100 }, { label: '200 Hz', value: 200 }, { label: '300 Hz', value: 300 }]"
                data-testid="acoustics-max-hz"
              />
            </div>
            <div
              v-if="modes.truncated"
              class="text-warning q-mb-sm"
              data-testid="acoustics-truncated"
            >
              {{ t('acoustics.truncated', { hz: modes.covered_hz }) }}
            </div>
            <div
              v-if="!modes.room.rectangular"
              class="text-warning q-mb-sm"
            >
              {{ t('acoustics.notRectangular') }}
            </div>

            <div class="row q-col-gutter-md">
              <div class="col-12 col-sm-6">
                <q-list
                  dense
                  bordered
                  separator
                  style="max-height: 320px; overflow: auto"
                  data-testid="acoustics-modes"
                >
                  <q-item
                    v-for="mode in modes.modes"
                    :key="mode.id"
                    clickable
                    :active="selected === mode.id"
                    active-class="bg-primary text-white"
                    :data-testid="`mode-${mode.id.replaceAll(',', '-')}`"
                    @click="selectMode(mode)"
                  >
                    <q-item-section>
                      <q-item-label>{{ mode.hz }} Hz</q-item-label>
                      <q-item-label caption>
                        <template v-if="mode.kind">
                          {{ t(`acoustics.kind.${mode.kind}`) }} · {{ mode.index.join(', ') }}
                        </template>
                        <template v-else>
                          {{ t('acoustics.kind.numeric', { n: mode.id.slice(1) }) }}
                        </template>
                      </q-item-label>
                    </q-item-section>
                    <q-item-section
                      v-if="mode.clustered"
                      side
                    >
                      <q-icon
                        name="warning"
                        color="warning"
                      >
                        <q-tooltip>{{ t('acoustics.clustered') }}</q-tooltip>
                      </q-icon>
                    </q-item-section>
                  </q-item>
                </q-list>
              </div>
              <div class="col-12 col-sm-6">
                <div
                  v-if="selected"
                  class="text-caption q-mb-xs"
                >
                  {{ t('acoustics.pressureHint') }}
                </div>
                <div
                  v-else
                  class="text-grey-5 text-caption"
                >
                  {{ t('acoustics.pickMode') }}
                </div>
                <canvas
                  ref="pressureCanvas"
                  class="full-width"
                  :class="{ hidden: !selected }"
                  data-testid="acoustics-pressure"
                />
              </div>
            </div>

            <div class="text-subtitle2 q-mt-md">
              {{ t('acoustics.subsTitle') }}
            </div>
            <div
              v-if="!modes.subs.length"
              class="text-grey-5 text-caption"
            >
              {{ t('acoustics.noSubs') }}
            </div>
            <q-list
              v-else
              dense
              data-testid="acoustics-subs"
            >
              <q-item
                v-for="sub in modes.subs"
                :key="sub.id"
              >
                <q-item-section>
                  <q-item-label>{{ sub.label }}</q-item-label>
                  <q-item-label caption>
                    {{ t('acoustics.subScore', { score: Math.round((sub.score ?? 0) * 100) }) }}
                    <template v-if="sub.weak.length">
                      · {{ t('acoustics.subWeak', { hz: sub.weak.join(', ') }) }}
                    </template>
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
          </template>
        </template>
      </q-card-section>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import { useQuasar } from 'quasar';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { paintPressure } from '@/utils/acoustics';

// Level-map settings, its result and the room modes (exact for a box room; solved numerically in
// the background for any other shape, `status: computing` until an acoustics.ready event). Used for a job
// (`scope="jobs"`) and for a venue's base rig (`scope="venues"`): both expose the same
// `/room-modes` endpoints, and differ only in the name of the ceiling field. The level map itself
// is drawn on the plan canvas; this dialog holds its two inputs (which the parent saves on the job
// or venue), says what it came out as, and lists the standing-wave modes with the pressure pattern
// of the chosen one so a sub can be placed away from a node.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  scope: { type: String, default: 'jobs', validator: (v) => ['jobs', 'venues'].includes(v) },
  scopeId: { type: String, required: true },
  // the room's ceiling height; a change (a co-editor's, or ours) reloads the modes
  ceilingCm: { type: Number, default: 0 },
  earCm: { type: Number, default: 170 },
  minSpl: { type: Number, default: 95 },
  coverage: { type: Object, default: null },
  // changes to the plot (a sub moved) reload the sub coupling
  plotKey: { type: String, default: '' },
  // bumped by the page on an acoustics.ready event: a numerical solve finished, load the modes
  modesVersion: { type: Number, default: 0 },
  // the level the maps are drawn for (the canvas level picker's; null = the lowest floor)
  level: { type: String, default: null },
  levelName: { type: String, default: '' },
  reflections: { type: Boolean, default: false },
  // the room's effective roofs and floors; a change of their geometry (a co-editor's edit, a venue
  // propagate) reloads the modes, which belong to one room shape
  surfaces: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue', 'update:earCm', 'update:minSpl', 'update:reflections', 'saved', 'select-mode']);

const $q = useQuasar();
const { t } = useI18n();

const modes = ref(null);
const maxHz = ref(200);
const selected = ref('');
const pressureCanvas = ref(null);
const ceilingDraft = ref(0);
const savingCeiling = ref(false);

async function loadModes() {
  if (!props.modelValue) return;
  try {
    modes.value = (await api.get(`/${props.scope}/${props.scopeId}/room-modes`, { params: { max_hz: maxHz.value } })).data;
    // a pick from before the room changed shape (a box mode on a now solved room) is gone
    if (selected.value && !(modes.value.modes || []).some((m) => m.id === selected.value)) selected.value = '';
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

async function drawPressure() {
  if (!selected.value) return;
  try {
    const { data } = await api.get(`/${props.scope}/${props.scopeId}/room-modes/pressure`, {
      params: { mode: selected.value, cell_cm: 50, ear_cm: props.earCm, ...(props.level ? { level: props.level } : {}) },
    });
    await nextTick();
    paintPressure(pressureCanvas.value, data);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function selectMode(mode) {
  selected.value = mode.id;
  drawPressure();
  // The same pattern is also offered as an overlay on the venue plan, where the stage and the
  // audience polygon make the nodal planes readable.
  emit('select-mode', selected.value);
}

async function saveCeiling() {
  savingCeiling.value = true;
  try {
    // a job holds a snapshot of its venue's ceiling height under a venue_ prefix
    const field = props.scope === 'venues' ? 'ceiling_height_cm' : 'venue_ceiling_height_cm';
    await api.patch(`/${props.scope}/${props.scopeId}`, { [field]: Number(ceilingDraft.value) });
    emit('saved');
    await loadModes();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    savingCeiling.value = false;
  }
}

watch(() => props.modelValue, loadModes);
// Geometry only, like the API's solve cache key (audio/mode_solver.py room_input): a material
// change alters no mode, so it does not reload the list.
const roomKey = computed(() =>
  JSON.stringify(props.surfaces.map((s) => [s.kind, s.polygon, s.heights_cm, Boolean(s.solid_below)])),
);
watch(() => [props.ceilingCm, props.plotKey, props.modesVersion, roomKey.value, maxHz.value], loadModes);
watch(() => [props.earCm, props.level], drawPressure);
</script>
