<template>
  <!-- The lamp check (#398): walk the rig and mark each fixture OK or faulty, with a note. Works
       without Link. Editors mark (data-edit); everyone on the job sees the marks live. A faulty
       unit linked to its Stockwire unit can be sent to Stockwire as a defect report, once. -->
  <q-expansion-item
    v-model="open"
    dense
    switch-toggle-side
    header-class="q-px-none"
    class="q-mb-md"
    data-testid="lamp-check"
  >
    <template #header>
      <q-item-section>
        <div class="row items-center q-gutter-sm">
          <div class="text-subtitle2">
            {{ t('lampCheck.title') }}
          </div>
          <EcStatusChip
            :tone="faultyCount ? 'danger' : checkedCount === fixtures.length && fixtures.length ? 'success' : 'neutral'"
            data-testid="lamp-progress"
          >
            {{ t('lampCheck.progress', { checked: checkedCount, total: fixtures.length, faulty: faultyCount }) }}
          </EcStatusChip>
        </div>
      </q-item-section>
    </template>

    <div class="row items-center q-gutter-sm q-mb-sm">
      <q-toggle
        v-model="uncheckedOnly"
        dense
        :label="t('lampCheck.uncheckedOnly')"
        data-view-ok
        data-testid="lamp-unchecked-only"
      />
      <q-space />
      <q-btn
        v-if="checkedCount"
        flat
        dense
        no-caps
        icon="restart_alt"
        :label="t('lampCheck.reset')"
        data-edit
        data-testid="lamp-reset"
        @click="confirmReset"
      />
    </div>

    <EcEmptyState
      v-if="!fixtures.length"
      dense
      icon="lightbulb"
      :text="t('lampCheck.empty')"
    />

    <q-list
      bordered
      separator
      class="rounded-borders"
    >
      <q-item
        v-for="row in shown"
        :key="row.attributes.fixture_id"
        :data-testid="`lamp-row-${row.attributes.fixture_id}`"
      >
        <q-item-section>
          <q-item-label>
            {{ labelOf(row) }}
          </q-item-label>
          <q-item-label
            v-if="healthOf(row).text"
            caption
            :class="healthOf(row).alert ? 'text-negative' : ''"
            :data-testid="`lamp-health-${row.attributes.fixture_id}`"
          >
            {{ healthOf(row).text }}
          </q-item-label>
          <q-item-label
            v-if="checkOf(row)"
            caption
          >
            {{ t('lampCheck.by', { by: checkOf(row).checked_by || '?', at: timeOf(checkOf(row).checked_at) }) }}
          </q-item-label>
          <q-input
            v-if="checkOf(row)?.status === 'faulty' || checkOf(row)?.note"
            :model-value="draftNote(row)"
            dense
            outlined
            autogrow
            class="q-mt-xs"
            :placeholder="t('lampCheck.notePlaceholder')"
            :aria-label="t('lampCheck.notePlaceholder')"
            :readonly="!auth.canEdit"
            data-edit
            :data-testid="`lamp-note-${row.attributes.fixture_id}`"
            @update:model-value="(v) => (notes[row.attributes.fixture_id] = v)"
            @blur="saveNote(row)"
            @keydown.enter.exact.prevent="saveNote(row)"
          />
          <div
            v-if="checkOf(row)?.status === 'faulty'"
            class="q-mt-xs"
          >
            <EcStatusChip
              v-if="checkOf(row).stockwire_defect_id"
              icon="check"
              :data-testid="`lamp-sent-${row.attributes.fixture_id}`"
            >
              {{ t('lampCheck.sent', { by: checkOf(row).stockwire_sent_by || '?' }) }}
            </EcStatusChip>
            <template v-else>
              <q-btn
                dense
                no-caps
                outline
                icon="build"
                color="negative"
                :label="t('lampCheck.send')"
                :disable="!row.stockwire_device_id"
                :loading="sending[row.attributes.fixture_id]"
                data-edit
                :data-testid="`lamp-send-${row.attributes.fixture_id}`"
                @click="send(row)"
              />
              <span
                v-if="!row.stockwire_device_id"
                class="text-caption text-grey-7 q-ml-sm"
              >
                {{ t('lampCheck.notLinked') }}
              </span>
            </template>
          </div>
          <div
            v-if="store.errorFor(jobId, row.attributes.fixture_id)"
            class="text-caption text-negative q-mt-xs"
            :data-testid="`lamp-error-${row.attributes.fixture_id}`"
          >
            {{ store.errorFor(jobId, row.attributes.fixture_id) }}
          </div>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap items-center q-gutter-xs">
            <q-btn
              v-if="identifyArmed"
              round
              dense
              flat
              icon="flash_on"
              color="warning"
              :aria-label="t('lightingIdentify.flash')"
              data-edit
              :data-testid="`lamp-identify-${row.attributes.fixture_id}`"
              @click="identify(row)"
            />
            <q-btn
              dense
              no-caps
              :outline="checkOf(row)?.status !== 'ok'"
              :unelevated="checkOf(row)?.status === 'ok'"
              color="positive"
              :label="t('lampCheck.ok')"
              data-edit
              :data-testid="`lamp-ok-${row.attributes.fixture_id}`"
              @click="toggle(row, 'ok')"
            />
            <q-btn
              dense
              no-caps
              :outline="checkOf(row)?.status !== 'faulty'"
              :unelevated="checkOf(row)?.status === 'faulty'"
              color="negative"
              :label="t('lampCheck.faulty')"
              data-edit
              :data-testid="`lamp-faulty-${row.attributes.fixture_id}`"
              @click="toggle(row, 'faulty')"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>
  </q-expansion-item>
</template>

<script setup>
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed, onMounted, reactive, ref, toRef } from 'vue';
import { useI18n } from 'vue-i18n';
import { useConfirm } from '@/composables/useConfirm';
import { useLightingIdentify } from '@/composables/useLightingIdentify';
import { useAuthStore } from '@/stores/auth';
import { useLightingChecksStore } from '@/stores/lightingChecks';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { rdmDevicesByFixture, rdmHealth } from '@/utils/rdmHealth';

const props = defineProps({
  jobId: { type: String, required: true },
  // The Lights tab's fixture rows (graph devices); only patched fixtures (with a fixture id).
  fixtures: { type: Array, default: () => [] },
});
const { t } = useI18n();
const confirm = useConfirm();
const auth = useAuthStore();
const store = useLightingChecksStore();
const { armed: identifyArmed, identify } = useLightingIdentify(toRef(props, 'jobId'));

const network = useLightingNetworkStore();
// Hours and status messages come from the job's last RDM check (Link protocol 38), if one ran.
const rdmDevices = computed(() => rdmDevicesByFixture(network.rdmReportFor(props.jobId)));
const healthOf = (row) => rdmHealth(rdmDevices.value[row.attributes.fixture_id], t);

const open = ref(false);
const uncheckedOnly = ref(false);
const notes = reactive({});
const sending = reactive({});

const fixtures = computed(() => props.fixtures.filter((f) => f.attributes?.fixture_id));
const checks = computed(() => store.checksFor(props.jobId));
const checkOf = (row) => checks.value[row.attributes.fixture_id] || null;
const checkedCount = computed(() => fixtures.value.filter((f) => checkOf(f)).length);
const faultyCount = computed(() => fixtures.value.filter((f) => checkOf(f)?.status === 'faulty').length);
const shown = computed(() => (uncheckedOnly.value ? fixtures.value.filter((f) => !checkOf(f)) : fixtures.value));

function labelOf(row) {
  const a = row.attributes || {};
  const at = Number.isInteger(a.universe) && Number.isInteger(a.dmx_address) ? `(${a.universe}/${a.dmx_address})` : '';
  return [a.fixture_type || row.name, a.location || a.purpose, at].filter(Boolean).join(' ');
}
const timeOf = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '');
const draftNote = (row) => notes[row.attributes.fixture_id] ?? checkOf(row)?.note ?? '';

// A second tap on the status that is already set takes the fixture back to unchecked.
async function toggle(row, status) {
  const fid = row.attributes.fixture_id;
  const current = checkOf(row);
  if (current?.status === status) {
    await store.clear(props.jobId, fid);
    delete notes[fid];
    return;
  }
  await store.mark(props.jobId, fid, status, draftNote(row));
}

async function saveNote(row) {
  const fid = row.attributes.fixture_id;
  const current = checkOf(row);
  if (!current || notes[fid] === undefined || notes[fid].trim() === current.note) return;
  const error = await store.mark(props.jobId, fid, current.status, notes[fid]);
  if (!error) delete notes[fid];
}

async function send(row) {
  const fid = row.attributes.fixture_id;
  await saveNote(row);
  sending[fid] = true;
  try {
    await store.sendToStockwire(props.jobId, fid);
  } finally {
    sending[fid] = false;
  }
}

function confirmReset() {
  confirm({
    title: t('lampCheck.reset'),
    message: t('lampCheck.resetConfirm'),
    okLabel: t('lampCheck.reset'),
    danger: true,
  }).onOk(async () => {
    try {
      await store.reset(props.jobId);
    } catch {
      /* the marks stay; the next load shows the truth */
    }
  });
}

onMounted(() => {
  store.load(props.jobId).catch(() => {});
});
</script>
