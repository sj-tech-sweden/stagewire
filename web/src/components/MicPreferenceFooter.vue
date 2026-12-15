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
            v-if="people_.length"
            :model-value="strength"
            :options="strengthOptions"
            emit-value
            map-options
            outlined
            dense
            :label="t('micplan.pref.strength')"
            :data-testid="`micplan-pref-strength-${channel.number}`"
            @update:model-value="setStrength"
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
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({
  channel: { type: Object, required: true },
  // {person_keys, strength, priority} (older: person_key, and one priority for both) or
  // null/undefined when this mic has no preference. `priority` is the mic's rank, `strength` how much
  // the named people should get it.
  pref: { type: Object, default: null },
  // The rundown's people: [{key, display}].
  people: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
});
// 'change' carries the new {person_key, person_keys, strength, priority}, or null to clear; the
// panel saves it.
const emit = defineEmits(['change']);
const { t } = useI18n();
// Collapse is local UI state only: it hides the summary text but keeps the edit (tune) button
// reachable, and it must survive a plan reload and behave identically in Plan and Show modes.
const collapsed = ref(false);

// What the user just picked, shown and built on until the saved plan catches up. The select is a
// multi-select: each pick is emitted and saved, and a second pick made before the first save has
// come back would otherwise be added to the *old* list and silently drop the first one. The
// optimistic value is dropped once the stored one equals it, or after a few seconds (a rejected or
// overridden save must not leave this tile showing something that was never stored).
const optimistic = ref(null);
let optimisticTimer = null;
const pref_ = computed(() => (optimistic.value ? optimistic.value.pref : props.pref));
// Field by field: the server stores the same values in another key order, and an empty wish as null.
const fingerprint = (p) => [(p?.person_keys || []).join(','), p?.strength || 0, p?.priority || 0].join('|');
const same = (a, b) => fingerprint(a) === fingerprint(b);
watch(
  () => props.pref,
  (stored) => {
    if (optimistic.value && same(stored, optimistic.value.pref)) {
      optimistic.value = null;
      clearTimeout(optimisticTimer);
    }
  },
);
onBeforeUnmount(() => clearTimeout(optimisticTimer));

// Everyone this mic is preferred for. Several people can be named (they share the mic when
// they never sing together); `person_key` is the older single form of the same thing.
const people_ = computed(() => {
  const keys = [...(pref_.value?.person_keys || []), ...(pref_.value?.person_key ? [pref_.value.person_key] : [])];
  return [...new Set(keys)];
});
// Stored before the split there was one priority: with people named it was the strength of the
// wish and the mic had no rank. Read it that way, as the server does.
const legacy = computed(() => !!people_.value.length && pref_.value?.strength == null);
const priority = computed(() => (legacy.value ? 0 : pref_.value?.priority || 0));
const strength = computed(() => {
  if (!people_.value.length) return 5;
  // a stored 0 counts as 1, like the solver; only a missing value shows the default 5
  return Math.max(1, (legacy.value ? pref_.value?.priority : pref_.value?.strength) ?? 5);
});
const isSet = computed(() => !!(people_.value.length || priority.value));
const personOptions = computed(() =>
  props.people.filter((p) => !p.ignored).map((p) => ({ label: p.display, value: p.key })),
);
// The mic's rank: 0 means "no rank".
const priorityOptions = [0, 1, 2, 3, 4, 5].map((n) => ({
  label: n === 0 ? t('micplan.pref.none') : String(n),
  value: n,
}));
// How strongly the named people should get the mic. Anyone who already has an accepted mic is only
// moved off it by 5, so that is the default and the first thing to try.
const strengthOptions = [1, 2, 3, 4, 5].map((n) => ({ label: String(n), value: n }));
const displayOf = (key) => props.people.find((p) => p.key === key)?.display || key;
const summary = computed(() => {
  const parts = [];
  if (people_.value.length) {
    parts.push(
      t('micplan.pref.forPerson', {
        person: people_.value.map(displayOf).join(', '),
        strength: strength.value,
      }),
    );
  }
  if (priority.value) parts.push(t('micplan.pref.rank', { priority: priority.value }));
  return parts.length ? parts.join(' · ') : t('micplan.pref.none');
});

// The three parts are saved together: who, how strongly, and the mic's own rank.
function emitPref(keys, strengthValue, rank) {
  const next = {
    person_key: keys[0] || null,
    person_keys: keys,
    strength: keys.length ? strengthValue : 0,
    priority: rank,
  };
  optimistic.value = { pref: next };
  clearTimeout(optimisticTimer);
  optimisticTimer = setTimeout(() => (optimistic.value = null), 4000);
  emit('change', next);
}
// Naming someone starts at the strongest, 5: anyone who already has an accepted mic is only moved
// off it by a strength of 5 (a weaker wish never outweighs the habit), so a lower default would
// look like the preference was ignored.
const setPeople = (keys) => emitPref(keys || [], keys?.length ? strength.value : 5, priority.value);
const setStrength = (value) => emitPref(people_.value, value, priority.value);
const setPriority = (value) => emitPref(people_.value, strength.value, value);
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
