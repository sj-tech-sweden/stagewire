<template>
  <ColourField
    v-if="own"
    :model-value="device.attributes?.model_color || own"
    class="q-mt-sm"
    :label="t('placement.modelColour')"
    :hint="t('placement.modelColourHint')"
    :clearable="!!device.attributes?.model_color"
    :disable="readonly"
    data-edit
    data-testid="place-model-colour"
    @update:model-value="pick"
  />
</template>

<script setup>
// The colour of an item's cloth or lacquer in the 3D view: drapes, sofas, guitars, a drum kit. Only
// shown when the item's 3D model has such a part (utils/plotModels.js). Without a pick it has the
// colour of its Stockwire product, or the model's own.
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import ColourField from '@/components/ColourField.vue';
import { ownModelColour } from '@/utils/plotModels';

const props = defineProps({
  device: { type: Object, required: true },
  readonly: { type: Boolean, default: false },
});
const emit = defineEmits(['save']);
const { t } = useI18n();

// What the linked product is drawn with, from Stockwire. The 3D view asks for the same; until the
// answer is here, or without Stockwire, the item counts as what it looks like on the plan.
const product = ref(null);
watch(
  () => props.device.stockwire_product_id,
  async (id) => {
    product.value = null;
    if (!id) return;
    try {
      const { data } = await api.get('/stockwire/product-models', { params: { ids: String(id) } });
      if (props.device.stockwire_product_id === id) product.value = data.models?.[String(id)] ?? null;
    } catch {
      // the plan's own look stands
    }
  },
  { immediate: true },
);
const own = computed(() => ownModelColour(props.device, product.value));

// '' takes the pick away: attributes are merged on the server, so a key that is left out would stay.
function pick(value) {
  const next = value && value !== own.value ? value : '';
  if (next !== (props.device.attributes?.model_color || '')) emit('save', { attributes: { model_color: next } });
}
</script>
