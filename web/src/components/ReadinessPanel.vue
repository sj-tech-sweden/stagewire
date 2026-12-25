<template>
  <div data-testid="readiness-panel">
    <div class="row items-center q-gutter-sm q-mb-md">
      <div class="text-h6">
        {{ t('readiness.title') }}
      </div>
      <EcStatusChip
        v-if="readiness.blockerCount"
        :label="t('readiness.blockers', { n: readiness.blockerCount })"
        tone="danger"
        data-testid="readiness-blocker-count"
      />
      <q-space />
      <q-btn
        flat
        dense
        no-caps
        icon="refresh"
        data-view-ok
        :loading="readiness.loading"
        :label="t('readiness.refresh')"
        data-testid="readiness-refresh"
        @click="readiness.load(jobId)"
      />
    </div>
    <div class="text-caption text-grey-6 q-mb-md">
      {{ t('readiness.hint') }}
    </div>

    <!-- Console check (#345): only reported here, never run by itself; the button opens the same
         dialog as the Sound tab's Link panel. -->
    <q-card
      flat
      bordered
      class="q-mb-md"
      data-testid="readiness-console-check"
    >
      <q-card-section class="row items-center q-gutter-sm">
        <q-icon
          name="tune"
          size="sm"
        />
        <div class="col">
          <div class="text-subtitle2">
            {{ t('readiness.consoleCheck') }}
          </div>
          <div
            class="text-caption"
            data-testid="readiness-console-check-result"
          >
            <template v-if="!readiness.consoleCheck">
              {{ t('readiness.consoleNever') }}
            </template>
            <template v-else-if="readiness.consoleCheck.error">
              {{ t('readiness.consoleError', { when: when(readiness.consoleCheck.at), error: readiness.consoleCheck.error }) }}
            </template>
            <template v-else>
              {{
                t('readiness.consoleResult', {
                  when: when(readiness.consoleCheck.at),
                  list: readiness.consoleCheck.list_name,
                  n: readiness.consoleCheck.differences,
                  unchecked: readiness.consoleCheck.unchecked,
                })
              }}
            </template>
          </div>
        </div>
        <q-btn
          flat
          dense
          no-caps
          icon="fact_check"
          data-view-ok
          :disable="!consoleUtility"
          :label="t('readiness.checkConsole')"
          data-testid="readiness-check-console"
          @click="driftOpen = true"
        >
          <q-tooltip v-if="!consoleUtility">
            {{ t('readiness.noLink') }}
          </q-tooltip>
        </q-btn>
      </q-card-section>
    </q-card>

    <div
      v-if="readiness.error && !readiness.loaded"
      class="text-negative"
    >
      {{ t('readiness.loadFailed') }}
    </div>
    <div
      v-else-if="readiness.loaded && !readiness.findings.length"
      class="q-pa-md"
      data-testid="readiness-empty"
    >
      <div
        class="text-subtitle1 row items-center q-gutter-sm"
        :class="emptyJob ? 'text-grey-7' : 'text-positive'"
      >
        <q-icon :name="emptyJob ? 'info' : 'check_circle'" />
        <span>{{ emptyJob ? t('readiness.nothingYet') : t('readiness.noProblems') }}</span>
      </div>
      <div class="text-caption text-grey-6 q-mt-xs">
        {{ t('readiness.checksRan', { checks: checkNames }) }}
      </div>
    </div>

    <div
      v-for="group in groups"
      :key="group.domain"
      class="q-mb-md"
      :data-testid="`readiness-domain-${group.domain}`"
    >
      <div class="text-subtitle1 q-mb-xs">
        {{ t(`readiness.domain.${group.domain}`) }}
      </div>
      <q-list
        bordered
        separator
        class="rounded-borders"
      >
        <q-item
          v-for="finding in group.findings"
          :key="finding.key"
          data-testid="readiness-finding"
          :data-code="finding.code"
          :data-severity="finding.severity"
          :class="{ 'readiness-acked': finding.ack }"
        >
          <q-item-section
            avatar
            top
          >
            <q-icon
              :name="finding.severity === 'blocker' ? 'error' : finding.ack ? 'check' : 'warning'"
              :color="finding.severity === 'blocker' ? 'negative' : finding.ack ? 'grey-6' : 'warning'"
            />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ t(finding.message, finding.params) }}</q-item-label>
            <q-item-label
              v-if="finding.params.detail"
              caption
            >
              {{ finding.params.detail }}
            </q-item-label>
            <q-item-label
              v-if="finding.ack"
              caption
              data-testid="readiness-ack-note"
            >
              {{ t('readiness.ackedBy', { name: finding.ack.acknowledged_by, when: when(finding.ack.acknowledged_at) }) }}
            </q-item-label>
            <!-- the actions sit under the text so a phone keeps the whole line readable -->
            <div class="row q-gutter-xs q-mt-xs">
              <q-btn
                dense
                flat
                no-caps
                size="sm"
                color="primary"
                icon="open_in_new"
                data-view-ok
                :label="t('readiness.open')"
                data-testid="readiness-open"
                @click="emit('open', finding)"
              />
              <q-btn
                v-if="finding.severity === 'warning'"
                dense
                flat
                no-caps
                size="sm"
                data-edit
                :icon="finding.ack ? 'undo' : 'done'"
                :label="finding.ack ? t('readiness.unack') : t('readiness.ack')"
                data-testid="readiness-ack"
                @click="toggleAck(finding)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
    </div>

    <ConsoleDriftDialog
      ref="driftDialog"
      v-model="driftOpen"
      :utility="consoleUtility"
      :can-edit="auth.canEdit"
    />
  </div>
</template>

<script setup>
// The job's "Ready for show" page (issue #379): every known problem across sound, lights, video,
// power, rigging and bookings, blockers first, each with a link to where it is fixed. It reports
// only: the one thing it writes is an acknowledgement of a warning ("known, fine for this show"),
// which editors may set and the API refuses for blockers. Opening a finding is the page's job
// (`open`), since it owns the workspace mode and the selection.
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useReadinessStore } from '@/stores/readiness';
import { useAuthStore } from '@/stores/auth';
import { useGraphStore } from '@/stores/graph';
import { useStockwireStore } from '@/stores/stockwire';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';
import { apiErrorText } from '@/utils/errors';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import ConsoleDriftDialog from '@/components/ConsoleDriftDialog.vue';

const props = defineProps({
  jobId: { type: String, required: true },
});
const emit = defineEmits(['open']);
const { t } = useI18n();
const $q = useQuasar();
const readiness = useReadinessStore();
const auth = useAuthStore();
const syncStore = useSyncUtilitiesStore();
const graph = useGraphStore();
const stockwire = useStockwireStore();

const DOMAINS = ['sound', 'lights', 'video', 'power', 'rigging', 'bookings'];
const groups = computed(() =>
  DOMAINS.map((domain) => ({ domain, findings: readiness.findings.filter((f) => f.domain === domain) })).filter(
    (g) => g.findings.length,
  ),
);
// Stockwire bookings are not checked in any useful sense while the integration is off.
const checkNames = computed(() =>
  readiness.checks
    .filter((c) => c !== 'bookings' || stockwire.isEnabled)
    .map((c) => t(`readiness.check.${c}`))
    .join(', '),
);
// An empty job has no problems only because it has nothing in it: say so instead of "ready".
const emptyJob = computed(() => !graph.loading && !graph.devices.length);

function when(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

async function toggleAck(finding) {
  try {
    await readiness.acknowledge(finding, !finding.ack);
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

// The console check needs a connected Link new enough to answer it (protocol 26, as LinkPanel),
// assigned to one of this job's lists. Its answer comes on the observer socket.
const DRIFT_MIN_PROTOCOL = 26;
const consoleUtility = computed(() => {
  for (const assignment of syncStore.assignments.filter((a) => a.job_id === props.jobId)) {
    const utility = syncStore.utilities.find((u) => u.id === assignment.utility_id);
    const protocol = utility?.capabilities?.protocol;
    if (utility?.connected && Number.isInteger(protocol) && protocol >= DRIFT_MIN_PROTOCOL) return utility;
  }
  return null;
});
const driftOpen = ref(false);
const driftDialog = ref(null);
const socket = useSyncUtilitiesSocket((event) => {
  if (event.type === 'sync.drift.report' || event.type === 'sync.drift.fixed') driftDialog.value?.onEvent(event);
});

onMounted(() => {
  readiness.load(props.jobId);
  syncStore.load().catch(() => {});
  socket.connect();
});
</script>

<style scoped>
.readiness-acked {
  opacity: 0.7;
}
</style>
