<template>
  <AppDialog
    :model-value="!!conflict"
    persistent
    :title="t('conflictDialog.title')"
    :subtitle="t('conflictDialog.body')"
    @update:model-value="onDiscard"
  >
    <div v-if="conflict">
      <q-list separator>
        <q-item
          v-for="item in conflict.conflicts"
          :key="item.field"
          class="column q-py-md"
        >
          <div class="text-subtitle2">
            {{ item.field }}
          </div>
          <q-option-group
            v-model="choices[item.field]"
            :options="[
              { value: 'mine', label: `${t('conflictDialog.mine')}: ${show(item.mine)}` },
              { value: 'theirs', label: `${t('conflictDialog.theirs')}: ${show(item.theirs)}` },
            ]"
            type="radio"
          />
        </q-item>
      </q-list>
    </div>
    <template #actions>
      <q-btn
        flat
        no-caps
        :label="t('conflictDialog.discard')"
        @click="onDiscard"
      />
      <q-btn
        unelevated
        color="primary"
        no-caps
        :label="t('conflictDialog.apply')"
        @click="emit('resolve', { ...choices })"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { reactive, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import AppDialog from '@/components/AppDialog.vue';

const props = defineProps({ conflict: { type: Object, default: null } });
const emit = defineEmits(['resolve', 'discard']);
const { t } = useI18n();
const choices = reactive({});

watch(
  () => props.conflict,
  (conflict) => {
    Object.keys(choices).forEach((key) => delete choices[key]);
    (conflict?.conflicts || []).forEach((item) => {
      choices[item.field] = 'theirs';
    });
  },
  { immediate: true },
);

const show = (value) => (value === null || value === undefined || value === '' ? '—' : String(value));
const onDiscard = () => emit('discard');
</script>
