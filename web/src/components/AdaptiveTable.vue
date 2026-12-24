<template>
  <EcTable
    :key="storageKey(auth.user?.id, tableId)"
    v-bind="$attrs"
    :storage-key="storageKey(auth.user?.id, tableId)"
    :test-prefix="testPrefix || tableId"
    :labels="labels"
  >
    <template
      v-for="(_, name) in $slots"
      #[name]="scope"
    >
      <slot
        :name="name"
        v-bind="scope || {}"
      />
    </template>
  </EcTable>
</template>

<script setup>
// The shared table with columns that can be chosen and resized, with this app's texts and a layout
// for each user and table.
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import EcTable from '@sj-tech-sweden/ui/vue/EcTable.vue';
import { useAuthStore } from '@/stores/auth';
import { storageKey } from '@/utils/columnLayout';

defineOptions({ inheritAttrs: false });
defineProps({
  tableId: { type: String, required: true },
  // start of the test ids (`<prefix>-columns`, `<prefix>-col-resize-<name>`); the table id when empty
  testPrefix: { type: String, default: '' },
});

const { t } = useI18n();
const auth = useAuthStore();
const labels = computed(() => ({
  columns: t('workspace.columns'),
  hint: t('workspace.columnsHint'),
  reset: t('workspace.columnsReset'),
  actions: t('workspace.columnActions'),
  resize: (name) => t('workspace.resizeColumn', { name }),
}));
</script>
