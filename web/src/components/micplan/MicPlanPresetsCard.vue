<template>
  <section
    class="q-mb-md"
    data-testid="micplan-presets-card"
  >
    <div class="row items-center q-gutter-sm">
      <q-btn
        flat
        dense
        round
        size="sm"
        :icon="collapsed ? 'expand_more' : 'expand_less'"
        :aria-label="t('presets.title')"
        data-testid="micplan-presets-toggle"
        @click="$emit('update:collapsed', !collapsed)"
      />
      <div class="text-subtitle2">
        {{ t('micplan.presetsCard') }}
      </div>
      <q-space />
      <!-- Show mode: the three live automation toggles are surfaced together as one control row. -->
      <div
        v-if="collapsed"
        class="row q-gutter-xs items-center"
      >
        <q-chip
          dense
          :color="liveNames ? 'positive' : 'grey-7'"
          text-color="white"
          :label="t('micplan.liveNames')"
          data-testid="micplan-presets-livenames-chip"
        />
        <q-chip
          dense
          :color="cfg.enabled ? 'positive' : 'grey-7'"
          text-color="white"
          :label="t('micplan.presetsApply')"
          data-testid="micplan-presets-apply-chip"
        />
        <q-chip
          dense
          :color="cfg.learn ? 'positive' : 'grey-7'"
          text-color="white"
          :label="t('micplan.presetsLearn')"
          data-testid="micplan-presets-learn-chip"
        />
      </div>
    </div>

    <div v-show="!collapsed">
      <MicPlanPresets
        :job-id="ctx.jobId"
        :list-id="ctx.listId"
        @edit="(kind, key, title) => $emit('edit', kind, key, title)"
      />
    </div>
  </section>
</template>

<script setup>
import { computed, inject } from 'vue';
import { useI18n } from 'vue-i18n';
import MicPlanPresets from '@/components/MicPlanPresets.vue';
import { usePresetState } from '@/composables/usePresetState';

const props = defineProps({
  collapsed: { type: Boolean, default: false },
});
defineEmits(['update:collapsed', 'edit']);

const { t } = useI18n();
const ctx = inject('micplan');

// Read the live automation state straight from the preset store so the Show-mode chips reflect what
// is actually set (the same source the presets card edits), without re-implementing the toggles.
const { cfg } = usePresetState(ctx.listId);
const liveNames = computed(() => ctx.plan.value?.config.live_names !== false);
</script>
