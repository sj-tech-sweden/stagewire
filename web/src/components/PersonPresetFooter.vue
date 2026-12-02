<template>
  <div
    class="person-presets"
    :data-testid="`presets-person-${person.key}`"
  >
    <div class="text-caption ellipsis">
      <q-icon
        name="tune"
        size="12px"
      />
      <template v-if="entry">
        {{ t('presets.capturedFrom', { source: entry.source, when: when(entry.captured_at) }) }}
        <q-badge
          v-if="entry.stale"
          color="warning"
          text-color="dark"
          :label="t('presets.outOfDate')"
        />
        <q-badge
          v-if="entry.learned_at"
          color="primary"
          :label="t('presets.learnedInShow')"
          :data-testid="`presets-learned-${person.key}`"
        >
          <q-tooltip>{{ when(entry.learned_at) }}</q-tooltip>
        </q-badge>
      </template>
      <template v-else>
        {{ t('presets.none') }}
      </template>
    </div>
    <div class="row items-center no-wrap q-mt-xs">
      <!-- One tap captures from the mic the plan put them on; the arrow picks another mic -->
      <q-btn-dropdown
        split
        flat
        dense
        no-caps
        color="primary"
        icon="tune"
        :label="$q.screen.lt.sm ? '' : t('presets.capture')"
        :disable="!canCapture || !defaultMic"
        :data-testid="`presets-capture-person-${person.key}`"
        @click="capture(defaultMic)"
      >
        <q-list dense>
          <q-item
            v-for="option in micOptions"
            :key="option.value"
            v-close-popup
            clickable
            :data-testid="`presets-capture-person-${person.key}-from-${option.value}`"
            @click="capture(option.value)"
          >
            <q-item-section>{{ t('presets.readFromMic', { mic: option.label }) }}</q-item-section>
          </q-item>
        </q-list>
      </q-btn-dropdown>
      <q-space />
      <q-btn
        v-if="entry && entry.can_revert"
        flat
        dense
        round
        size="sm"
        icon="undo"
        :aria-label="t('presets.undoLearned')"
        :disable="busy"
        :data-testid="`presets-revert-person-${person.key}`"
        @click="act(store.revertPreset(jobId, listId, person.key))"
      >
        <q-tooltip>{{ t('presets.undoLearned') }}</q-tooltip>
      </q-btn>
      <q-btn
        v-if="entry"
        flat
        dense
        round
        size="sm"
        color="primary"
        icon="edit"
        :aria-label="t('presets.edit')"
        :data-testid="`presets-edit-person-${person.key}`"
        @click="emit('edit', 'person', person.key, person.display)"
      />
      <q-btn
        v-if="entry"
        flat
        dense
        round
        size="sm"
        color="negative"
        icon="delete"
        :aria-label="t('presets.remove')"
        :disable="busy"
        :data-testid="`presets-delete-person-${person.key}`"
        @click="act(store.deletePreset(jobId, listId, 'person', person.key))"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, toRef } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useMicPlanStore } from '@/stores/micplan';
import { usePresetState } from '@/composables/usePresetState';

const props = defineProps({
  jobId: { type: String, required: true },
  listId: { type: String, required: true },
  person: { type: Object, required: true },
});
const emit = defineEmits(['edit']);
const { t } = useI18n();
const $q = useQuasar();
const store = useMicPlanStore();
const { canCapture, busy, stored, micOptions, when, defaultMicFor } = usePresetState(
  toRef(props, 'listId'),
);
const entry = computed(() => stored.value[props.person.key] || null);
const defaultMic = computed(() => defaultMicFor(props.person));
// The store shows a failure in the panel's error banner; a click must not also throw.
const act = (promise) => promise.catch(() => {});
const capture = (channelId) =>
  act(
    store.capturePreset(props.jobId, props.listId, {
      kind: 'person',
      key: props.person.key,
      channel_id: channelId,
    }),
  );
</script>

<style scoped>
.person-presets {
  margin-top: 6px;
  padding-top: 4px;
  border-top: 1px solid rgba(128, 128, 128, 0.25);
}
</style>
