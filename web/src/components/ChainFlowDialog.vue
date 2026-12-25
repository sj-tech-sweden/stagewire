<template>
  <AppDialog
    :model-value="modelValue"
    :title="title"
    :size="depth(steps) > 4 ? 'full' : 'xl'"
    data-testid="chain-flow-dialog"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <div data-testid="chain-flow">
      <DmxFlowDiagram
        v-if="steps.length"
        :steps="steps"
        readonly
        inspectable
        @edit-device="(id) => emit('device', id)"
      />
      <EcEmptyState
        v-else
        icon="route"
        :title="t('workspace.chainEmpty')"
      />
    </div>
    <template #actions>
      <q-btn
        v-close-popup
        flat
        no-caps
        :label="t('workspace.closeFlow')"
      />
      <q-btn
        color="primary"
        no-caps
        icon="route"
        :label="t('workspace.editChain')"
        data-testid="flow-edit-chain"
        @click="emit('edit')"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { useI18n } from 'vue-i18n';
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import AppDialog from '@/components/AppDialog.vue';
import DmxFlowDiagram from '@/components/DmxFlowDiagram.vue';

// The signal flow of one chain as a diagram (source, then each device with its connectors and
// ports, branches side by side). It reuses the DMX flow diagram; editing stays in the chain
// dialog, reached from here.
defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
  steps: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue', 'edit', 'device']);
const { t } = useI18n();

// How many devices the longest branch passes. Four fit in the largest fixed width (1100 px); a longer
// chain (patch devices plus the wireless hops) takes the width of the screen, so it needs no scrolling.
function depth(steps) {
  return steps.reduce((most, step) => Math.max(most, 1 + depth(step.children || [])), 0);
}
</script>
