<template>
  <!-- A Performer on the plot tied to a person in the mic plan (the names in the Ontime rundown):
       the same person in both places. Stored on the element as attributes.micplan_person
       { list_id, key, name }: the list's mic plan and the person key it uses (micplan/parsing.py
       person_key), plus the name as the plan showed it when picked. -->
  <div
    class="q-mb-sm"
    data-testid="performer-micplan"
  >
    <q-select
      :model-value="current"
      dense
      outlined
      clearable
      emit-value
      map-options
      :options="options"
      :loading="loading"
      :label="t('stagePlot.micplanPerson.label')"
      :hint="hint"
      :readonly="readonly"
      data-edit
      data-testid="performer-micplan-person"
      @focus="load"
      @update:model-value="pick"
    >
      <template #no-option>
        <q-item>
          <q-item-section class="text-grey-6">
            {{ t('stagePlot.micplanPerson.none') }}
          </q-item-section>
        </q-item>
      </template>
    </q-select>
    <div
      v-if="link && person"
      class="text-caption q-mt-xs"
      data-testid="performer-micplan-mic"
    >
      {{ mic ? t('stagePlot.micplanPerson.mic', { mic }) : t('stagePlot.micplanPerson.noMic') }}
      <!-- their mic is not one of this item's channels yet: one tap links it, so the channel list
           above and the mic plan say the same thing -->
      <q-btn
        v-if="micNode && !micLinked && !readonly"
        dense
        flat
        no-caps
        size="sm"
        color="primary"
        icon="link"
        data-edit
        class="q-ml-xs"
        :disable="linkBusy || Boolean(micOwner)"
        :label="t('stagePlot.micplanPerson.linkMic')"
        data-testid="performer-micplan-link-mic"
        @click="linkChannelIds([...ownIds, String(legacyId(micNode))])"
      />
      <div
        v-if="micOwner && !micLinked"
        class="text-grey-7"
      >
        {{ t('stagePlot.channelOnItem', { item: micOwner }) }}
      </div>
    </div>
    <!-- the accepted plan, song by song: someone who changes mic mid-show is easy to follow -->
    <q-expansion-item
      v-if="songs.length"
      dense
      dense-toggle
      icon="queue_music"
      class="q-mt-xs"
      :label="t('stagePlot.micplanPerson.perSong')"
      data-view-ok
      data-testid="performer-micplan-songs"
    >
      <q-list
        dense
        separator
      >
        <q-item
          v-for="song in songs"
          :key="song.event_id"
          :active="song.event_id === liveSong"
          data-testid="performer-micplan-song"
        >
          <q-item-section class="ellipsis">
            {{ [song.cue, song.title].filter(Boolean).join(' ') }}
          </q-item-section>
          <q-item-section
            side
            :class="song.mics.length ? 'text-weight-medium' : 'text-grey-6'"
          >
            {{ song.mics.length ? song.mics.join(', ') : '–' }}
          </q-item-section>
        </q-item>
      </q-list>
    </q-expansion-item>
  </div>
</template>

<script setup>
// The mic plans are read lazily (the first time the picker is opened, or when a linked performer is
// shown), one GET per channel list, through the mic plan store, so its realtime reloads keep them fresh.
import { computed, inject, ref, watch } from 'vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';
import { useMicPlanStore } from '@/stores/micplan';
import { legacyId } from '@/utils/graphViews';
import { songMics } from '@/utils/performerMic';

const { channelOwners, device, graphDevices, jobId, linkBusy, linkChannelIds, ownIds, readonly, save, t } =
  inject(DEVICE_INSPECTOR);
const micplan = useMicPlanStore();
const loading = ref(false);

const link = computed(() => {
  const l = device.value?.attributes?.micplan_person;
  return l && l.list_id && l.key ? l : null;
});
const current = computed(() => (link.value ? `${link.value.list_id}|${link.value.key}` : null));
const lists = computed(() => (graphDevices.value || []).filter((d) => d.kind === 'channel_list'));

async function load() {
  if (!jobId.value || loading.value) return;
  loading.value = true;
  try {
    await Promise.all(
      lists.value
        .map((l) => String(legacyId(l)))
        .filter((id) => !micplan.plans[id])
        .map((id) => micplan.load(jobId.value, id).catch(() => null)),
    );
  } finally {
    loading.value = false;
  }
}
// a linked performer shows its mic without opening the picker
watch(link, (l) => l && void load(), { immediate: true });

const people = computed(() =>
  lists.value.flatMap((l) => {
    const plan = micplan.plans[String(legacyId(l))];
    return (plan?.people || [])
      .filter((p) => !p.ignored)
      .map((p) => ({ ...p, list_id: plan.list_id, list_name: plan.list_name, channels: plan.channels || [] }));
  }),
);
const several = computed(() => new Set(people.value.map((p) => p.list_id)).size > 1);
const options = computed(() =>
  people.value.map((p) => ({
    value: `${p.list_id}|${p.key}`,
    label: several.value ? `${p.display} · ${p.list_name}` : p.display,
  })),
);
const person = computed(() =>
  link.value ? people.value.find((p) => p.list_id === link.value.list_id && p.key === link.value.key) || null : null,
);
// the mic the accepted plan gives them (or the one they are pinned to)
const mic = computed(() => {
  const p = person.value;
  const id = p?.accepted_channel_id || p?.pin_channel_id;
  const c = id ? p.channels.find((x) => x.id === id) : null;
  return c ? [c.number, c.label].filter((v) => v != null && v !== '').join(' ') : '';
});
const plan = computed(() => (link.value ? micplan.plans[String(link.value.list_id)] : null));
const songs = computed(() => (link.value ? songMics(plan.value, link.value.key) : []));
const liveSong = computed(() => plan.value?.live?.event_id || null);
// the plan's mic as a channel node of this job (the plan names channels by their node id)
const micNode = computed(() => {
  const p = person.value;
  const id = p?.accepted_channel_id || p?.pin_channel_id;
  if (!id) return null;
  return (graphDevices.value || []).find((d) => d.kind === 'channel' && (d.id === id || String(legacyId(d)) === String(id))) || null;
});
const micLinked = computed(() => micNode.value && ownIds.value.map(String).includes(String(legacyId(micNode.value))));
const micOwner = computed(() => (micNode.value ? channelOwners.value.get(legacyId(micNode.value)) || '' : ''));
const hint = computed(() => {
  if (!link.value) return t('stagePlot.micplanPerson.hint');
  const name = person.value?.display || link.value.name;
  // a different name on the plot is kept: say who it is in the plan
  return name && name !== device.value?.name ? t('stagePlot.micplanPerson.inPlan', { name }) : '';
});

function pick(value) {
  if (!value) {
    save({ attributes: { micplan_person: null } });
    return;
  }
  const p = people.value.find((x) => `${x.list_id}|${x.key}` === value);
  if (!p) return;
  // a typed name is kept (the plan name is shown beside it); an empty or still default name is
  // filled from the plan (Samuel, 2026-12-25)
  const name = String(device.value?.name ?? '').trim();
  const unnamed = !name || name === t('stagePlot.types.performer') || name === 'Performer';
  save({
    ...(unnamed ? { name: p.display } : {}),
    attributes: { micplan_person: { list_id: p.list_id, key: p.key, name: p.display } },
  });
}
</script>
