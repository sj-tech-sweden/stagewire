<template>
  <!-- One mic's soft preference: who should get it, or how good it is. Sits under the tile (not
       inside it: the tile is a button, and a menu with fields cannot live inside a button). -->
  <div
    class="mic-pref"
    :data-testid="`micplan-pref-${channel.number}`"
  >
    <q-icon
      :name="collapsed ? 'chevron_right' : 'expand_more'"
      size="14px"
      class="cursor-pointer mic-pref-toggle"
      :aria-label="collapsed ? t('micplan.pref.expand') : t('micplan.pref.collapse')"
      @click="collapsed = !collapsed"
    />
    <span
      v-if="!collapsed"
      :class="['mic-pref-text', { 'is-set': isSet }]"
      :title="summary"
    >
      <q-icon
        name="star"
        size="12px"
      />
      <!-- the test id is on the label alone: the icon is a font ligature whose name is also text -->
      <span :data-testid="`micplan-pref-summary-${channel.number}`">{{ summary }}</span>
    </span>
    <q-btn
      flat
      dense
      round
      size="sm"
      icon="tune"
      :aria-label="t('micplan.pref.edit')"
      :disable="disabled"
      :data-testid="`micplan-pref-edit-${channel.number}`"
    >
      <q-menu
        class="mic-pref-menu"
        anchor="bottom right"
        self="top right"
      >
        <div class="q-pa-sm column q-gutter-sm mic-pref-form">
          <q-select
            :model-value="people_"
            :options="personOptions"
            multiple
            use-chips
            emit-value
            map-options
            clearable
            outlined
            dense
            :label="t('micplan.pref.person')"
            :data-testid="`micplan-pref-person-${channel.number}`"
            @update:model-value="setPeople"
          />
          <q-select
            :model-value="priority"
            :options="priorityOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('micplan.pref.priority')"
            :data-testid="`micplan-pref-priority-${channel.number}`"
            @update:model-value="setPriority"
          />
          <div class="text-caption text-grey-7">
            {{ t('micplan.pref.hint') }}
          </div>
          <q-btn
            v-if="isSet"
            flat
            dense
            no-caps
            color="negative"
            :label="t('micplan.pref.clear')"
            :data-testid="`micplan-pref-clear-${channel.number}`"
            @click="emit('change', null)"
          />
        </div>
      </q-menu>
    </q-btn>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  channel: { type: Object, required: true },
  // {person_keys, priority} (older: person_key) or null/undefined when this mic has no preference.
  pref: { type: Object, default: null },
  // The rundown's people: [{key, display}].
  people: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
});
// 'change' carries the new {person_key, person_keys, priority}, or null to clear; the panel saves it.
const emit = defineEmits(['change']);
const { t } = useI18n();
// Collapse is local UI state only: it hides the summary text but keeps the edit (tune) button
// reachable, and it must survive a plan reload and behave identically in Plan and Show modes.
const collapsed = ref(false);

// Everyone this mic is preferred for. Several people can be named (they share the mic when
// they never sing together); `person_key` is the older single form of the same thing.
const people_ = computed(() => {
  const keys = [...(props.pref?.person_keys || []), ...(props.pref?.person_key ? [props.pref.person_key] : [])];
  return [...new Set(keys)];
});
const priority = computed(() => props.pref?.priority || 0);
const isSet = computed(() => !!(people_.value.length || priority.value));
const personOptions = computed(() =>
  props.people.filter((p) => !p.ignored).map((p) => ({ label: p.display, value: p.key })),
);
// 0 means "no rank" for a general preference; a person's wish counts as at least 1 (the server
// does the same), so offering 0 next to a person would only be confusing.
const priorityOptions = computed(() =>
  [0, 1, 2, 3, 4, 5]
    .filter((n) => n > 0 || !people_.value.length)
    .map((n) => ({ label: n === 0 ? t('micplan.pref.none') : String(n), value: n })),
);
const displayOf = (key) => props.people.find((p) => p.key === key)?.display || key;
const summary = computed(() => {
  if (people_.value.length) {
    return t('micplan.pref.forPerson', {
      person: people_.value.map(displayOf).join(', '),
      priority: Math.max(1, priority.value),
    });
  }
  return priority.value ? t('micplan.pref.rank', { priority: priority.value }) : t('micplan.pref.none');
});

function setPeople(keys) {
  const list = keys || [];
  // Picking someone with no priority yet starts at the strongest, 5: anyone who already has an
  // accepted mic is only moved off it by a priority of 5 (a weaker wish never outweighs the
  // habit), so a lower default would look like the preference was ignored.
  emit('change', {
    person_key: list[0] || null,
    person_keys: list,
    priority: list.length ? Math.max(priority.value, 5) : priority.value,
  });
}
function setPriority(value) {
  emit('change', { person_key: people_.value[0] || null, person_keys: people_.value, priority: value });
}
</script>

<style scoped>
.mic-pref {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2px;
  padding: 2px 6px;
  border: 1px solid rgba(128, 128, 128, 0.4);
  border-top: 0;
  font-size: 0.68rem;
}
.mic-pref-text {
  overflow: hidden;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
  opacity: 0.6;
}
.mic-pref-text.is-set {
  opacity: 1;
}
.mic-pref-form {
  min-width: 240px;
  max-width: 90vw;
}
</style>
