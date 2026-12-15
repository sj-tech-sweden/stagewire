<template>
  <!-- Read-only overview of the WHOLE mic plan: who is on which mic in every song, with the
       switches (a mic changing person) highlighted, for planning. It reads `plan.overview`, which
       the plan GET already carries, so a co-editor's change arrives through the usual
       `micplan.upsert` re-read: no polling and no second source of truth here. Desktop: matrix with
       mics as columns and songs as rows. Phone (`lt.sm`): one stacked card per song. -->
  <div class="q-mb-md">
    <q-btn
      outline
      color="primary"
      no-caps
      icon="grid_view"
      :label="t('micplan.overview.button')"
      :disable="!plan"
      data-testid="micplan-overview-open"
      @click="open = true"
    />

    <q-dialog
      v-model="open"
      :maximized="$q.screen.lt.sm"
    >
      <q-card
        style="min-width: 340px; width: 1100px; max-width: 98vw"
        data-testid="micplan-overview"
      >
        <q-card-section class="row items-center no-wrap">
          <div class="col text-h6">
            {{ t('micplan.overview.title') }}
          </div>
          <q-chip
            v-if="matrix.switches"
            dense
            color="warning"
            text-color="dark"
            data-testid="micplan-overview-switches"
          >
            {{ t('micplan.overview.switches', { n: matrix.switches }) }}
          </q-chip>
          <q-btn
            flat
            round
            dense
            icon="close"
            :aria-label="t('micplan.overview.close')"
            data-testid="micplan-overview-close"
            @click="open = false"
          />
        </q-card-section>

        <q-card-section class="scroll q-pt-none">
          <div
            v-if="source === 'none' || !matrix.rows.length"
            class="text-caption text-grey-7"
            data-testid="micplan-overview-empty"
          >
            {{ t('micplan.overview.empty') }}
          </div>
          <template v-else>
            <div
              class="text-caption text-grey-7 q-mb-sm"
              data-testid="micplan-overview-source"
              :data-source="source"
            >
              {{ source === 'accepted' ? t('micplan.overview.hintAccepted') : t('micplan.overview.hintProposal') }}
            </div>

            <q-btn-toggle
              v-model="view"
              no-caps
              spread
              unelevated
              dense
              toggle-color="primary"
              color="grey-3"
              text-color="dark"
              class="q-mb-sm"
              :options="[
                { label: t('micplan.overview.viewFull'), value: 'full', attrs: { 'data-testid': 'micplan-overview-view-full' } },
                { label: t('micplan.overview.viewMatrix'), value: 'matrix', attrs: { 'data-testid': 'micplan-overview-view-matrix' } },
              ]"
            />

            <!-- Full view: the crew/share view's own component, so the two never drift apart. -->
            <CrewMicPlan
              v-if="view === 'full'"
              :plan="crewPlan"
              data-testid="micplan-overview-full"
            />

            <!-- Phone: one card per song, only the mics that carry someone. -->
            <q-list
              v-else-if="$q.screen.lt.sm"
              class="column q-gutter-sm"
              data-testid="micplan-overview-cards"
            >
              <q-card
                v-for="row in matrix.rows"
                :key="row.eventId"
                flat
                bordered
                :data-testid="`micplan-overview-card-${row.eventId}`"
              >
                <q-card-section class="q-pb-xs text-subtitle2">
                  {{ row.title }}
                  <span
                    v-if="row.cue"
                    class="text-caption text-grey-7 q-ml-xs"
                  >{{ row.cue }}</span>
                </q-card-section>
                <q-item
                  v-for="cell in row.occupied"
                  :key="cell.number"
                  dense
                  :class="{ 'overview-changed': cell.changed }"
                  :data-testid="`micplan-overview-card-cell-${row.eventId}-${cell.number}`"
                  :data-changed="cell.changed ? 'true' : 'false'"
                >
                  <q-item-section side>
                    <span class="text-weight-medium">{{ cell.label }}</span>
                  </q-item-section>
                  <q-item-section>
                    {{ cell.name }}
                    <q-item-label
                      v-if="cell.changed || cell.playsOnly"
                      caption
                    >
                      {{ detail(cell) }}
                    </q-item-label>
                  </q-item-section>
                </q-item>
                <q-item v-if="!row.occupied.length">
                  <q-item-section class="text-grey-6">
                    —
                  </q-item-section>
                </q-item>
              </q-card>
            </q-list>

            <!-- Desktop: songs down, mics across. -->
            <div
              v-else
              class="overview-scroll"
            >
              <table
                class="overview-table"
                data-testid="micplan-overview-matrix"
              >
                <thead>
                  <tr>
                    <th class="text-left">
                      {{ t('micplan.overview.song') }}
                    </th>
                    <th
                      v-for="mic in matrix.mics"
                      :key="mic.number"
                      class="text-left"
                    >
                      {{ mic.label }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="row in matrix.rows"
                    :key="row.eventId"
                    :data-testid="`micplan-overview-row-${row.eventId}`"
                  >
                    <th class="text-left overview-song">
                      {{ row.title }}
                      <span
                        v-if="row.cue"
                        class="text-caption text-grey-7 q-ml-xs"
                      >{{ row.cue }}</span>
                    </th>
                    <td
                      v-for="cell in row.cells"
                      :key="cell.number"
                      :class="{ 'overview-changed': cell.changed }"
                      :data-testid="`micplan-overview-cell-${row.eventId}-${cell.number}`"
                      :data-changed="cell.changed ? 'true' : 'false'"
                    >
                      {{ cell.name }}
                      <div
                        v-if="cell.name && (cell.changed || cell.playsOnly)"
                        class="text-caption text-grey-7"
                      >
                        {{ detail(cell) }}
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </q-card-section>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { computed, inject, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import CrewMicPlan from '@/components/CrewMicPlan.vue';
import { buildMatrix, toCrewShape } from '@/utils/micPlanOverview';

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const open = ref(false);

// The chosen view is remembered per browser when storage works, never required.
const VIEW_KEY = 'stagewire.micplan.overview.view';
function storedView() {
  try {
    return localStorage.getItem(VIEW_KEY) === 'full' ? 'full' : 'matrix';
  } catch {
    return 'matrix';
  }
}
const view = ref(storedView());
watch(view, (v) => {
  try {
    localStorage.setItem(VIEW_KEY, v);
  } catch {
    /* blocked storage: the choice just is not remembered */
  }
});
const crewPlan = computed(() =>
  toCrewShape(plan.value?.overview, plan.value?.list_name || '', ctx.listId || ''),
);

const source = computed(() => plan.value?.overview?.source || 'none');
const matrix = computed(() => buildMatrix(plan.value?.overview));

// The small line under a highlighted cell: who it was taken from (a swap) or that the mic was idle.
function detail(cell) {
  const parts = [];
  if (cell.changed) {
    parts.push(
      cell.from ? t('micplan.overview.from', { name: cell.from }) : t('micplan.overview.newOnMic'),
    );
  }
  if (cell.playsOnly) parts.push(t('micplan.overview.playsOnly'));
  return parts.join(' · ');
}
</script>

<style scoped>
.overview-scroll {
  overflow-x: auto;
}
.overview-table {
  border-collapse: collapse;
  width: 100%;
}
.overview-table th,
.overview-table td {
  border: 1px solid rgba(128, 128, 128, 0.3);
  padding: 6px 10px;
  vertical-align: top;
}
.overview-song {
  white-space: nowrap;
}
/* The switch: the mic carries someone else than in the previous song. */
.overview-changed {
  background: rgba(251, 192, 45, 0.28);
  font-weight: 600;
}
</style>
