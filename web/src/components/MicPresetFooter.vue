<template>
  <div
    class="mic-presets"
    :data-testid="`presets-mic-${channel.number}`"
  >
    <!-- Clickable header: status stays visible, the chevron folds the capture/edit/delete actions.
         Local UI state only, so it survives a plan reload and is identical in Plan and Show modes. -->
    <div
      class="row items-center no-wrap q-gutter-xs cursor-pointer"
      :data-testid="`presets-mic-header-${channel.number}`"
      @click="collapsed = !collapsed"
    >
      <q-icon
        :name="collapsed ? 'chevron_right' : 'expand_more'"
        size="14px"
        class="cursor-pointer"
        :aria-label="collapsed ? t('presets.expand') : t('presets.collapse')"
      />
      <div
        :class="['mic-presets-text col', { 'text-warning': info.state === 'none' }]"
        :title="info.text"
      >
        <q-icon
          :name="info.state === 'none' ? 'warning_amber' : 'tune'"
          size="12px"
        />
        {{ info.text }}
      </div>
    </div>
    <div
      v-if="!collapsed"
      class="mic-presets-actions"
    >
      <q-btn
        flat
        dense
        round
        size="sm"
        icon="mic"
        :aria-label="t('presets.captureBaseline')"
        :disable="!canCapture"
        :data-testid="`presets-capture-mic-${channel.number}`"
        @click="act(store.capturePreset(jobId, listId, { kind: 'baseline', channel_id: channel.id }))"
      >
        <q-tooltip>{{ t('presets.captureBaseline') }}</q-tooltip>
      </q-btn>
      <q-btn
        v-if="info.own"
        flat
        dense
        round
        size="sm"
        color="primary"
        icon="edit"
        :aria-label="t('presets.edit')"
        :data-testid="`presets-edit-mic-${channel.number}`"
        @click="emit('edit', 'baseline', channel.id, channel.label)"
      />
      <q-btn
        v-if="info.own"
        flat
        dense
        round
        size="sm"
        color="negative"
        icon="delete"
        data-edit
        :aria-label="t('presets.remove')"
        :disable="busy"
        :data-testid="`presets-delete-mic-${channel.number}`"
        @click="act(store.deletePreset(jobId, listId, 'baseline', channel.id))"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, ref, toRef } from 'vue';
import { useI18n } from 'vue-i18n';
import { useMicPlanStore } from '@/stores/micplan';
import { usePresetState } from '@/composables/usePresetState';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
  channel: { type: Object, required: true },
});
const emit = defineEmits(['edit']);
const { t } = useI18n();
const store = useMicPlanStore();
const { canCapture, busy, micInfo } = usePresetState(toRef(props, 'listId'));
const info = computed(() => micInfo(props.channel));
// Collapse is local UI state only: the preset data is unchanged, so it must survive a plan reload
// (which replaces the whole plan object) and behave identically in Plan and Show modes.
const collapsed = ref(false);
// The store shows a failure in the panel's error banner; a click must not also throw.
const act = (promise) => promise.catch(() => {});
</script>

<style scoped>
.mic-presets {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 3px 6px 4px;
  border: 1px solid rgba(128, 128, 128, 0.4);
  border-top: 0;
  border-radius: 0 0 6px 6px;
  font-size: 0.68rem;
}
.mic-presets-text {
  overflow: hidden;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
  opacity: 0.85;
}
.mic-presets-actions {
  display: flex;
  justify-content: flex-end;
}
</style>
