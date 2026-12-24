<template>
  <AppDialog
    :model-value="modelValue"
    :title="t('stockwire.availabilityTitle')"
    size="lg"
    closable
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <div
      v-if="job"
      class="text-subtitle2 text-grey-7 q-mb-xs"
    >
      {{ t('stockwire.dateRangeLabel') }}:
      <span data-testid="availability-range">{{ job.start_date || '—' }} → {{ job.end_date || '—' }}</span>
    </div>
    <div class="text-caption text-grey-6 q-mb-md">
      {{ t('stockwire.availabilityHint') }}
    </div>

    <div
      v-if="loading"
      class="text-center q-pa-lg"
    >
      <q-spinner
        color="primary"
        size="2em"
      />
    </div>
    <template v-else-if="availability">
      <EcBanner
        v-if="!availability.configured"
        class="q-mb-md"
        :text="t('stockwire.notConfigured')"
      />
      <EcBanner
        v-else-if="availability.missing_dates"
        tone="warning"
        class="q-mb-md"
        :text="t('stockwire.missingDates')"
      />
      <q-list
        v-else
        bordered
        separator
      >
        <q-item
          v-for="item in availability.items"
          :key="item.product_id"
          data-testid="availability-row"
        >
          <q-item-section>
            <q-item-label>{{ item.product_name || `#${item.product_id}` }}</q-item-label>
            <q-item-label caption>
              {{ t('stockwire.available') }}: {{ item.available }}
              · {{ t('stockwire.needed') }}: {{ item.needed }}
              <span v-if="item.total || item.reserved">
                · {{ t('stockwire.availabilityDetail', { total: item.total, reserved: item.reserved }) }}
              </span>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <EcStatusChip
              :tone="item.short ? 'danger' : 'success'"
            >
              {{ item.short ? t('stockwire.shortBy', { n: item.needed - item.available }) : t('stockwire.inStock') }}
            </EcStatusChip>
          </q-item-section>
        </q-item>
        <q-item v-if="!availability.items.length">
          <q-item-section class="text-grey-6">
            {{ t('stockwire.availabilityEmpty') }}
          </q-item-section>
        </q-item>
      </q-list>
    </template>
  </AppDialog>
</template>

<script setup>
import { ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useStockwireStore } from '@/stores/stockwire';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import AppDialog from '@/components/AppDialog.vue';

// Job-level availability: the minimum Stockwire stock per product across the job's date range
// compared to how many the job needs. Surfaced from the workspace header; the data is cached in
// the stockwire store so the device dialog can reuse it inline without a second request.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: String, required: true },
  job: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue']);
const { t } = useI18n();
const stockwire = useStockwireStore();
const loading = ref(false);
const availability = ref(null);

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return;
    loading.value = true;
    availability.value = null;
    try {
      availability.value = await stockwire.getJobAvailability(props.jobId);
    } finally {
      loading.value = false;
    }
  },
);
</script>
