<template>
  <section
    class="q-mb-md"
    data-testid="micplan-writelog"
  >
    <!-- Collapsed: a single status pill; expand on click to inspect the exact strings written. -->
    <q-chip
      v-if="collapsed"
      dense
      clickable
      :color="failed ? 'orange-8' : 'green-7'"
      text-color="white"
      :icon="failed ? 'warning' : 'check_circle'"
      :data-testid="failed ? 'micplan-writelog-failed' : 'micplan-writelog-pill'"
      @click="$emit('update:collapsed', false)"
    >
      <span data-testid="micplan-write-status">{{ statusLabel }}</span>
    </q-chip>

    <!-- Expanded: the outcome of the last write, with each song's result. -->
    <div
      v-else
      data-testid="micplan-write"
    >
      <div class="row items-center q-gutter-sm">
        <div class="text-subtitle2">
          {{ t('micplan.writeLogTitle') }}
        </div>
        <EcStatusChip
          :tone="writeTone"
          :label="statusLabel"
          data-testid="micplan-write-status"
        />
        <q-space />
        <q-btn
          flat
          dense
          round
          size="sm"
          icon="expand_less"
          :aria-label="t('micplan.writeLogCollapse')"
          data-testid="micplan-writelog-toggle"
          @click="$emit('update:collapsed', true)"
        />
        <q-btn
          v-if="canRetry"
          flat
          dense
          no-caps
          color="negative"
          icon="refresh"
          :label="t('micplan.retryWrite')"
          :disable="ctx.busy.value"
          data-testid="micplan-retry-write"
          @click="ctx.actions.retryWrite()"
        />
      </div>
      <q-list
        v-if="results.length"
        dense
        separator
        class="q-mt-xs"
      >
        <q-item
          v-for="r in results"
          :key="`${r.event_id}:${r.key}`"
        >
          <q-item-section>
            <q-item-label>
              {{ r.title || r.event_id }}
              <span
                v-if="r.field === 'changes'"
                class="text-caption text-grey-6"
              > · {{ changesField }}</span>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <EcStatusChip
              :label="t(`micplan.result.${r.status}`)"
              :tone="r.status === 'written' ? 'success' : 'warning'"
            />
          </q-item-section>
        </q-item>
      </q-list>
      <div
        v-if="plan.last_write?.skipped_for_old_link"
        class="text-caption text-warning q-mt-xs"
        data-testid="micplan-skipped-old-link"
      >
        {{ t('micplan.skippedOldLink', { field: changesField }) }}
      </div>
    </div>
  </section>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  collapsed: { type: Boolean, default: false },
});
defineEmits(['update:collapsed']);

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;

const failed = computed(() => plan.value?.last_write?.status === 'failed');
const results = computed(() => plan.value?.last_write?.results || []);
const changesField = computed(() => plan.value?.config.changes_field || 'Mikbyten');
const statusLabel = computed(() =>
  t(`micplan.write.${plan.value?.last_write?.status || 'pending'}`),
);
const writeTone = computed(
  () =>
    ({ done: 'success', failed: 'danger', pending: 'info', queued: 'warning' })[
      plan.value?.last_write?.status
    ] || 'neutral',
);
// Retry is offered when nothing has answered yet (queued / failed) or when a finished write left
// songs unwritten (edited in Ontime meanwhile, rundown not loaded, ...).
const canRetry = computed(() => {
  const last = plan.value?.last_write;
  if (!last) return false;
  if (last.status === 'queued' || last.status === 'failed') return true;
  return last.status === 'done' && (last.results || []).some((r) => r.status !== 'written');
});
</script>
