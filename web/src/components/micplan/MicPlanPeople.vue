<template>
  <section
    class="q-mb-md"
    data-testid="micplan-people"
  >
    <div class="row items-center q-gutter-sm q-mb-xs">
      <div class="text-subtitle2">
        {{ t('micplan.people') }}
      </div>
      <q-space />
      <q-select
        :model-value="sort"
        :options="sortOptions"
        emit-value
        map-options
        outlined
        dense
        class="col-auto"
        style="min-width: 150px"
        :label="t('micplan.peopleSort')"
        data-testid="micplan-people-sort"
        @update:model-value="(v) => (sort = v)"
      />
      <q-toggle
        :model-value="showHidden"
        :label="t('micplan.peopleShowHidden')"
        dense
        data-testid="micplan-people-show-hidden"
        @update:model-value="(v) => (showHidden = v)"
      />
    </div>
    <div class="text-caption text-grey-7 q-mb-sm">
      {{ t('micplan.peopleHint') }}
    </div>

    <div
      v-if="plan && !visiblePeople.length"
      class="text-caption text-grey-7 q-mb-md"
    >
      {{ t('micplan.noPeople') }}
    </div>

    <div
      v-else-if="plan"
      class="person-grid q-mb-md"
    >
      <q-card
        v-for="person in visiblePeople"
        :key="person.key"
        flat
        bordered
        :class="['person-card', { 'is-ignored': person.ignored }]"
        :data-testid="`micplan-person-${person.key}`"
      >
        <div class="row items-start no-wrap">
          <div class="col ellipsis">
            <div :class="['person-name ellipsis', { 'text-strike': person.ignored }]">
              {{ person.display }}
            </div>
            <div class="text-caption text-grey-6 ellipsis">
              {{ t('micplan.songsCount', { n: person.songs }) }}
              <span v-if="person.accepted_channel_id">
                · {{ channelLabel(person.accepted_channel_id) }}
              </span>
            </div>
            <!-- Preset ready: this person has a captured preset (and it is not stale vs the scope). -->
            <q-badge
              v-if="presetReady(person)"
              color="positive"
              class="q-mt-xs"
              :data-testid="`micplan-person-ready-${person.key}`"
            >
              {{ t('micplan.peoplePresetReady') }}
            </q-badge>
          </div>
          <q-btn
            flat
            round
            dense
            :icon="person.ignored ? 'visibility_off' : 'visibility'"
            :aria-label="t('micplan.toggleIgnore')"
            :disable="ctx.busy.value"
            :data-testid="`micplan-ignore-${person.key}`"
            @click="ctx.actions.toggleIgnore(person)"
          />
        </div>
        <q-select
          :model-value="person.pin_channel_id"
          :options="ctx.channelOptions.value"
          emit-value
          map-options
          outlined
          dense
          clearable
          class="q-mt-xs"
          :disable="ctx.busy.value || person.ignored"
          :label="t('micplan.pin')"
          :data-testid="`micplan-pin-${person.key}`"
          @update:model-value="(v) => ctx.actions.setPin(person, v)"
        />
        <!-- Set by hand: several people on the same mic share it (a group). It only builds a
             proposal; nothing changes until it is accepted. -->
        <q-select
          :model-value="person.manual_channel_id"
          :options="ctx.channelOptions.value"
          emit-value
          map-options
          outlined
          dense
          clearable
          class="q-mt-xs"
          :disable="ctx.busy.value || person.ignored"
          :label="t('micplan.manualMic')"
          :data-testid="`micplan-manual-${person.key}`"
          @update:model-value="(v) => ctx.actions.setManual(person, v)"
        />
        <q-select
          :model-value="plan.config.person_types?.[person.key] || 'handheld'"
          :options="micTypeOptions"
          emit-value
          map-options
          outlined
          dense
          class="q-mt-xs"
          :disable="ctx.busy.value || person.ignored"
          :label="t('micplan.need.typeLabel')"
          :data-testid="`micneed-type-select-${person.key}`"
          @update:model-value="(v) => ctx.actions.setMicType(person, v)"
        />
        <PersonPresetFooter
          v-if="!person.ignored"
          :job-id="ctx.jobId"
          :list-id="ctx.listId"
          :person="person"
          @edit="ctx.actions.openEditor"
        />
      </q-card>
    </div>

    <q-chip
      v-if="hiddenCount"
      dense
      clickable
      icon="visibility_off"
      :label="t('micplan.peopleHiddenCount', { n: hiddenCount })"
      data-testid="micplan-people-hidden-chip"
      @click="showHidden = true"
    />
  </section>
</template>

<script setup>
import { computed, inject, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import PersonPresetFooter from '@/components/PersonPresetFooter.vue';

const { t } = useI18n();
const ctx = inject('micplan');
const plan = ctx.plan;
const channelLabel = ctx.channelLabel;

const sort = ref('songCount');
const showHidden = ref(false);
const sortOptions = [
  { label: t('micplan.peopleSortSongCount'), value: 'songCount' },
  { label: t('micplan.peopleSortAlpha'), value: 'alpha' },
  { label: t('micplan.peopleSortChannel'), value: 'channel' },
];const micTypeOptions = ['handheld', 'headset', 'lavalier', 'instrument'].map((value) => ({
  value,
  label: t(`micplan.need.types.${value}`),
}));

const visiblePeople = computed(() => {
  const people = plan.value?.people || [];
  const list = showHidden.value ? people : people.filter((p) => !p.ignored);
  const sorted = [...list];
  if (sort.value === 'songCount') sorted.sort((a, b) => b.songs - a.songs);
  else if (sort.value === 'alpha') sorted.sort((a, b) => a.display.localeCompare(b.display));
  else if (sort.value === 'channel') {
    const num = (id) => plan.value?.channels.find((c) => c.id === id)?.number ?? 1e9;
    sorted.sort((a, b) => num(a.accepted_channel_id) - num(b.accepted_channel_id));
  }
  return sorted;
});
const hiddenCount = computed(
  () => (plan.value?.people || []).filter((p) => p.ignored).length,
);

// A person's preset is "ready" once captured. The server does not flag people presets stale, so a
// captured preset is enough to show the badge (a missing soundcheck capture is then easy to spot).
function presetReady(person) {
  return !!plan.value?.presets?.people?.[person.key]?.captured_at;
}
</script>

<style scoped>
.person-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 8px;
}
.person-card {
  padding: 8px 10px;
}
.person-card.is-ignored {
  opacity: 0.6;
}
.person-name {
  font-weight: 600;
}
</style>
