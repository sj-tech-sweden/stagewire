<template>
  <!-- Ripple patch (issue #331): copy one row's hand-made chain onto the rows after it, every hop
       one socket further per row. The server plans it (api/app/domains/audio/ripple.py) and refuses
       rather than guesses; the dialog asks for a dry run whenever the last row changes, shows the
       plan as rows × hops, and writes only after the user confirms. When a port runs out the user
       picks "patch the rows that fit" or "patch nothing"; a taken socket is asked about with the
       same move dialog as every other patch. It is a dialog, so it works the same by tap on a
       phone, where the table becomes one card per row. -->
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      :style="$q.screen.lt.sm ? '' : 'width: 720px; max-width: 94vw'"
      data-testid="ripple-dialog"
    >
      <q-card-section class="text-h6">
        {{ t('ripple.title', { name: template?.label || '' }) }}
      </q-card-section>
      <q-card-section class="q-pt-none column q-gutter-sm">
        <div class="text-body2 text-grey-5">
          {{ t('ripple.intro') }}
        </div>
        <div
          v-if="rowIds"
          class="text-body2"
          data-testid="ripple-fixed-rows"
        >
          {{ t('ripple.fixedRows', { names: fixedNames }) }}
        </div>
        <div
          v-else-if="!after.length"
          class="text-body2"
          data-testid="ripple-nothing-after"
        >
          {{ t('ripple.nothingAfter') }}
        </div>
        <q-select
          v-else
          v-model="last"
          dense
          outlined
          emit-value
          map-options
          :options="lastOptions"
          :label="t('ripple.through')"
          data-testid="ripple-last"
        />
        <q-banner
          v-if="refused.length"
          dense
          rounded
          class="bg-negative text-white"
          data-testid="ripple-refused"
        >
          <div>{{ t('ripple.refused') }}</div>
          <ul class="q-my-xs q-pl-md">
            <li
              v-for="reason in refused"
              :key="reason"
            >
              {{ reason }}
            </li>
          </ul>
        </q-banner>
        <div
          v-else-if="error"
          class="text-negative text-body2"
          data-testid="ripple-error"
        >
          {{ error }}
        </div>
        <template v-else-if="plan">
          <q-banner
            v-for="o in plan.overflow"
            :key="`${o.device_id}-${o.port_id}`"
            dense
            rounded
            class="bg-warning text-dark"
            data-testid="ripple-overflow"
          >
            {{ t('ripple.overflow', { port: o.label, missing: o.missing }, o.missing) }}
            {{ t('ripple.fitRows', { fits: plan.fits, total: plan.rows.length }, plan.rows.length) }}
          </q-banner>
          <q-banner
            v-for="d in plan.similar || []"
            :key="d.device_id"
            dense
            rounded
            class="bg-blue-grey-9 text-white"
            data-testid="ripple-similar"
          >
            {{ t('ripple.similarAdded', { name: d.name }) }}
            <div
              v-for="(c, i) in d.cables"
              :key="i"
              class="text-caption"
            >
              {{ c.from }} → {{ c.to }}
            </div>
            <div
              v-if="!d.cables.length"
              class="text-caption"
            >
              {{ t('ripple.similarNoCables') }}
            </div>
          </q-banner>
          <q-banner
            v-if="selfClash.length"
            dense
            rounded
            class="bg-negative text-white"
            data-testid="ripple-self-clash"
          >
            {{ t('ripple.selfClash', { sockets: selfClash.join(', ') }) }}
          </q-banner>
          <q-banner
            v-else-if="plan.taken.length"
            dense
            rounded
            class="bg-orange-9 text-white"
            data-testid="ripple-taken"
          >
            {{ t('ripple.taken', { sockets: takenText }) }}
          </q-banner>
          <div
            v-if="$q.screen.lt.sm"
            class="column q-gutter-sm"
          >
            <q-card
              v-for="row in table"
              :key="row.id"
              flat
              bordered
              :class="{ 'ripple-unfit': !row.fits }"
              data-testid="ripple-row"
            >
              <q-card-section class="q-py-sm">
                <div class="text-subtitle2">
                  {{ row.label }}
                </div>
                <div
                  v-for="col in columns"
                  :key="col.key"
                  class="row justify-between text-body2"
                >
                  <span class="text-grey-5">{{ col.label }}</span>
                  <span
                    :class="cellClass(row, row.cells[col.i])"
                    :title="cellTitle(row.cells[col.i])"
                    data-testid="ripple-cell"
                  >{{ row.cells[col.i]?.text }}</span>
                </div>
              </q-card-section>
            </q-card>
          </div>
          <q-markup-table
            v-else
            dense
            flat
            bordered
            class="ripple-table"
            data-testid="ripple-table"
          >
            <thead>
              <tr>
                <th class="text-left">
                  {{ t('ripple.row') }}
                </th>
                <th
                  v-for="col in columns"
                  :key="col.key"
                  class="text-left"
                >
                  {{ col.label }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in table"
                :key="row.id"
                :class="{ 'ripple-unfit': !row.fits }"
                data-testid="ripple-row"
              >
                <td>{{ row.label }}</td>
                <td
                  v-for="col in columns"
                  :key="col.key"
                  :class="cellClass(row, row.cells[col.i])"
                  :title="cellTitle(row.cells[col.i])"
                  data-testid="ripple-cell"
                >
                  {{ row.cells[col.i]?.text }}
                </td>
              </tr>
            </tbody>
          </q-markup-table>
          <div
            v-if="gapRows"
            class="text-caption text-grey-5"
            data-testid="ripple-gaps"
          >
            {{ t('ripple.gaps', { count: gapRows }, gapRows) }}
          </div>
        </template>
        <!-- #332: continue on another device like the one that runs out, wired like it. Outside the
             plan branch, so a refused add can be unticked again -->
        <q-checkbox
          v-for="d in offerable"
          :key="d.device_id"
          :model-value="similar.includes(d.device_id)"
          dense
          :label="t('ripple.addSimilar', { device: d.device })"
          data-testid="ripple-add-similar"
          @update:model-value="toggleSimilar(d.device_id)"
        />
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="plan?.overflow?.length ? t('ripple.nothing') : t('common.cancel')"
          data-testid="ripple-cancel"
          @click="emit('update:modelValue', false)"
        />
        <q-btn
          v-if="plan?.overflow?.length"
          color="primary"
          no-caps
          :label="t('ripple.applyFit', { count: plan.fits }, plan.fits)"
          :loading="busy"
          :disable="!plan.fits || blocked"
          data-testid="ripple-apply-fit"
          @click="apply(true)"
        />
        <q-btn
          v-else
          color="primary"
          no-caps
          :label="t('ripple.apply', { count: plan?.rows?.length || 0 }, plan?.rows?.length || 0)"
          :loading="busy"
          :disable="!plan || blocked"
          data-testid="ripple-apply"
          @click="apply(false)"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { isCancelled } from '@/utils/patching';
import { rippleColumns, rippleTable, rowsAfter, similarOffers } from '@/utils/ripple';
import { usePatch } from '@/composables/usePatch';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // `/jobs/<id>`: ripple patch is a job route
  root: { type: String, required: true },
  listId: { type: String, required: true },
  kind: { type: String, default: 'channel' }, // channel | bus
  // the row whose chain is copied: { id, label, number }
  template: { type: Object, default: null },
  // every row of the list (channels or buses): { id, label, number }
  rows: { type: Array, default: () => [] },
  // a fixed set of rows to patch instead of "through" a picked last row (the channels the add
  // dialog just made, #333): ids from `rows`, all after the template
  rowIds: { type: Array, default: null },
});
const emit = defineEmits(['update:modelValue', 'done']);
const { t } = useI18n();
const $q = useQuasar();
const patcher = usePatch();

const after = computed(() => rowsAfter(props.rows, props.template));
const lastOptions = computed(() => after.value.map((r) => ({ value: r.id, label: r.label })));
const last = ref(null);
const plan = ref(null);
const refused = ref([]);
const error = ref('');
const busy = ref(false);
// #332: the devices this ripple runs out on (from the plan without added devices), and those the
// user chose to add another of
const offerable = ref([]);
const similar = ref([]);
function toggleSimilar(id) {
  similar.value = similar.value.includes(id) ? similar.value.filter((x) => x !== id) : [...similar.value, id];
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    plan.value = null;
    refused.value = [];
    error.value = '';
    offerable.value = [];
    similar.value = [];
    // default: every row after the template ("select the last channel")
    last.value = after.value.length ? after.value[after.value.length - 1].id : null;
  },
  { immediate: true },
);

const chosen = computed(() => {
  if (props.rowIds) {
    const wanted = new Set(props.rowIds.map(String));
    return after.value.filter((r) => wanted.has(String(r.id))).map((r) => r.id);
  }
  const end = after.value.findIndex((r) => r.id === last.value);
  return end < 0 ? [] : after.value.slice(0, end + 1).map((r) => r.id);
});
const fixedNames = computed(() => {
  const wanted = new Set((props.rowIds || []).map(String));
  return after.value.filter((r) => wanted.has(String(r.id))).map((r) => r.label).join(', ');
});
const url = computed(() => `${props.root}/channel-lists/${props.listId}/ripple-patch`);
const body = (extra) => {
  const rows =
    props.kind === 'bus'
      ? { template_bus_id: props.template?.id, bus_ids: chosen.value }
      : { template_channel_id: props.template?.id, channel_ids: chosen.value };
  return { ...rows, similar_device_ids: similar.value, ...extra };
};

function showError(err) {
  const detail = err?.response?.data?.detail;
  if (detail?.code === 'ripple_refused') refused.value = detail.reasons || [detail.message];
  else error.value = apiErrorText(err);
}

// Ask for the plan whenever the last row changes; a newer answer always wins (`asked`).
let asked = 0;
watch(
  [() => props.modelValue, last, () => props.rowIds, similar],
  async ([open], old) => {
    plan.value = null;
    refused.value = [];
    error.value = '';
    // other rows run out elsewhere: the offer is asked again, without added devices
    const rowsChanged = !old || old[1] !== last.value || old[2] !== props.rowIds;
    if (rowsChanged && similar.value.length) {
      similar.value = [];
      return; // the watch runs again for the cleared choice
    }
    // bumped before any early return, so an answer still on its way for an earlier choice (or an
    // earlier opening of the dialog) is dropped rather than shown under this one
    const mine = ++asked;
    if (!open || !props.template || !chosen.value.length) return;
    try {
      const { data } = await api.post(url.value, body({ dry_run: true }));
      if (mine !== asked) return;
      plan.value = data;
      if (!similar.value.length) offerable.value = similarOffers(data.overflow);
    } catch (err) {
      if (mine === asked) showError(err);
    }
  },
  { immediate: true },
);

const columns = computed(() => rippleColumns(plan.value));
const table = computed(() => rippleTable(plan.value));
const gapRows = computed(() => table.value.filter((r) => r.gaps && r.fits).length);
// A taken socket held by one of the chosen rows is the write clashing with itself (a side the
// template does not step, left where it was): the server refuses it even with move, so it is
// shown as something to fix by hand, and nothing can be applied.
const chosenSet = computed(() => new Set(chosen.value.map(String)));
const selfClash = computed(() =>
  (plan.value?.taken || [])
    .filter((x) => chosenSet.value.has(String(x.occupant?.id)) || chosenSet.value.has(String(x.occupant?.node_id)))
    .map((x) => `${x.label} (${x.occupant?.label || '?'})`),
);
const blocked = computed(() => !!error.value || refused.value.length > 0 || selfClash.value.length > 0);
const takenText = computed(() =>
  (plan.value?.taken || []).map((x) => `${x.label} (${x.occupant?.label || '?'})`).join(', '),
);

function cellClass(row, cell) {
  if (!row.fits) return 'text-negative ripple-out';
  return cell?.taken?.length ? 'text-warning text-weight-bold ripple-taken' : '';
}
const cellTitle = (cell) => (cell?.taken?.length ? t('ripple.usedBy', { holders: cell.taken.join(', ') }) : '');

// Write the plan. A taken socket asks "move it here?" (usePatch) and retries with move; with
// `fitOnly` only the rows that fit are patched and the rest are left as they are.
async function apply(fitOnly) {
  busy.value = true;
  try {
    const res = await patcher.withMove((move) =>
      api.post(url.value, body({ fit_only: fitOnly }), move ? { params: { move: true } } : undefined),
    );
    if (isCancelled(res)) return;
    $q.notify({ type: 'positive', message: t('ripple.done', { count: res.data.applied }, res.data.applied) });
    emit('done');
    emit('update:modelValue', false);
  } catch (err) {
    showError(err);
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.ripple-table {
  max-height: 50vh;
  overflow: auto;
}
.ripple-out {
  text-decoration: line-through;
}
</style>
