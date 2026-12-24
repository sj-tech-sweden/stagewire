<template>
  <!-- Draw order on the plan: items with a higher number are drawn on top (a laptop "on" a desk).
       Shared by the object and the gear inspector so both offer the same three controls. -->
  <div class="row items-center q-gutter-xs q-mb-sm">
    <NumberField
      :model-value="order"
      nullable
      class="col"
      :label="t('stagePlot.presets.stackOrder')"
      :data-testid="`${testidPrefix}-stack-order`"
      @update:model-value="(v) => emit('set', v ?? 0)"
    />
    <q-btn
      dense
      no-caps
      icon="flip_to_front"
      data-edit
      :label="t('stagePlot.presets.bringToFront')"
      :data-testid="`${testidPrefix}-bring-to-front`"
      @click="emit('front')"
    />
    <q-btn
      dense
      no-caps
      icon="flip_to_back"
      data-edit
      :label="t('stagePlot.presets.sendToBack')"
      :data-testid="`${testidPrefix}-send-to-back`"
      @click="emit('back')"
    />
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n';
import NumberField from '@/components/NumberField.vue';

defineProps({
  order: { type: Number, default: 0 },
  // 'element' for plot objects (the ids the specs already use), 'gear' for placed gear
  testidPrefix: { type: String, default: 'element' },
});
const emit = defineEmits(['set', 'front', 'back']);
const { t } = useI18n();
</script>
