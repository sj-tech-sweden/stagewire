<template>
  <section
    class="q-mb-md"
    data-testid="micplan-solver"
  >
    <div class="row items-center q-gutter-sm">
      <q-btn
        flat
        dense
        round
        size="sm"
        :icon="collapsed ? 'expand_more' : 'expand_less'"
        :aria-label="t('micplan.need.title')"
        data-testid="micplan-solver-toggle"
        @click="$emit('update:collapsed', !collapsed)"
      />
      <div class="text-subtitle2">
        {{ t('micplan.need.title') }}
      </div>
    </div>

    <div v-if="!collapsed">
      <MicNeedCard
        :plan="plan"
        :busy="ctx.busy.value"
        data-testid="micplan-need-card"
        @save="(extra) => ctx.actions.saveNeed(extra)"
      />

      <!-- Suggest / review, with the readiness line sitting right next to it. -->
      <div class="row items-center q-gutter-sm q-mt-sm">
        <q-btn
          color="primary"
          no-caps
          icon="auto_fix_high"
          data-edit
          :label="t('micplan.suggest')"
          :loading="ctx.busy.value"
          :disable="ctx.busy.value || !plan?.snapshot.song_count"
          data-testid="micplan-suggest"
          @click="ctx.actions.suggest()"
        />
        <q-btn
          v-if="proposal"
          color="positive"
          no-caps
          icon="rate_review"
          :label="t('micplan.review')"
          data-testid="micplan-review"
          @click="$emit('review')"
        />
        <EcStatusChip
          v-if="readiness"
          :tone="proposal && !proposal.feasible ? 'warning' : 'success'"
          data-testid="micplan-solver-status"
        >
          {{ readiness }}
        </EcStatusChip>
        <span
          v-else-if="plan && !plan.snapshot.song_count"
          class="text-caption text-grey-7"
          data-testid="micplan-suggest-hint"
        >
          {{ t('micplan.suggestNeedsRundown') }}
        </span>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import MicNeedCard from '@/components/MicNeedCard.vue';

const props = defineProps({
  collapsed: { type: Boolean, default: false },
});
defineEmits(['update:collapsed', 'review']);

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const proposal = computed(() => plan.value?.proposal || null);

const readiness = computed(() => {
  if (!proposal.value) return '';
  if (!proposal.value.feasible) {
    return t('micplan.solverNeedMore', { n: proposal.value.needed_mics ?? '?' });
  }
  return t('micplan.solverReady');
});
</script>
