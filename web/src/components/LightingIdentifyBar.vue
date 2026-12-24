<template>
  <!-- Identify (Link protocol 37). With identify on, a flash button shows on every fixture row;
       tapping it makes the job's linked Link flash that fixture over sACN at a priority above the
       console's, repeating the console's output for everything else. Identify takes over output,
       so it is editors only (data-edit), it has a clear on/off switch, and while it runs everyone
       on the job sees what is flashing, through which Link, by whom and until when, with Stop. -->
  <div
    v-if="utility || linkedOld || status.active"
    class="q-mb-md"
    data-testid="lighting-identify"
  >
    <div
      v-if="utility"
      class="row items-center q-col-gutter-sm"
    >
      <div class="col-auto">
        <q-toggle
          :model-value="armed"
          color="warning"
          :label="t('lightingIdentify.toggle')"
          data-edit
          data-testid="identify-toggle"
          @update:model-value="setArmed"
        />
      </div>
      <div class="col-auto">
        <q-select
          :model-value="minutes"
          :options="minuteOptions"
          emit-value
          map-options
          dense
          outlined
          options-dense
          style="min-width: 130px"
          :label="t('lightingIdentify.minutes')"
          data-edit
          data-testid="identify-minutes"
          @update:model-value="(v) => (store.identifyMinutes[jobId] = v)"
        />
      </div>
      <div
        v-if="armed"
        class="col-12 col-sm text-caption text-grey-7"
      >
        {{ t(onPlot ? 'lightingIdentify.armedHintPlot' : 'lightingIdentify.armedHint', { link: utility.name }) }}
      </div>
    </div>
    <div
      v-else-if="linkedOld"
      class="text-caption text-grey-7"
    >
      {{ t('lightingIdentify.oldLink') }}
    </div>

    <q-banner
      v-if="status.active"
      dense
      rounded
      class="bg-warning text-black q-mt-sm"
      data-testid="identify-status"
    >
      <template #avatar>
        <q-icon name="flare" />
      </template>
      {{ statusText }}
      <div
        v-if="mirrorNote"
        class="text-caption"
        data-testid="identify-mirror"
      >
        {{ mirrorNote }}
      </div>
      <template #action>
        <q-btn
          v-if="activeRow"
          flat
          no-caps
          color="black"
          icon="tune"
          :label="t('lightingIdentify.editChannels')"
          data-edit
          data-testid="identify-edit-channels"
          @click="store.identifyNeedsChannel[jobId] = activeRow"
        />
        <q-btn
          flat
          no-caps
          color="black"
          icon="stop"
          :label="t('lightingIdentify.stop')"
          data-edit
          data-testid="identify-stop"
          @click="stop"
        />
      </template>
    </q-banner>
    <div
      v-if="lastEnded"
      class="text-caption text-grey-7 q-mt-xs"
      data-testid="identify-ended"
    >
      {{ lastEnded }}
    </div>
    <div
      v-if="error"
      class="text-caption text-negative q-mt-xs"
      data-testid="identify-error"
    >
      {{ error }}
    </div>

    <!-- The identify channels of a fixture's mode, set once per mode: the dimmer and, on a
         fixture that mixes its colour, red/green/blue (or white). They all flash together, so
         an RGB fixture whose colour channels sit at 0 still lights up. Opens by itself when a
         fixture's mode has none, and from the banner to change them. -->
    <q-dialog
      :model-value="!!needsChannel"
      @update:model-value="(v) => !v && (store.identifyNeedsChannel[jobId] = null)"
    >
      <q-card
        style="width: 440px; max-width: 95vw"
        data-testid="identify-channel-dialog"
      >
        <q-card-section class="text-h6">
          {{ t('lightingIdentify.channelTitle', { mode: modeName }) }}
        </q-card-section>
        <q-card-section class="q-pt-none">
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('lightingIdentify.channelHint') }}
          </div>
          <div
            v-for="(row, i) in rows"
            :key="i"
            class="row q-col-gutter-sm items-center q-mb-xs"
          >
            <NumberField
              v-model="row.offset"
              live
              nullable
              integer
              class="col"
              :min="1"
              :max="footprint"
              :label="t('lightingIdentify.channel', { n: footprint })"
              :data-testid="`identify-channel-${i}`"
            />
            <NumberField
              v-model="row.value"
              live
              nullable
              integer
              class="col"
              :min="1"
              :max="255"
              :label="t('lightingIdentify.level')"
              :data-testid="`identify-level-${i}`"
            />
            <div class="col-auto">
              <q-btn
                flat
                dense
                round
                icon="close"
                :disable="rows.length === 1"
                :aria-label="t('workspace.remove')"
                @click="rows.splice(i, 1)"
              />
            </div>
          </div>
          <q-btn
            flat
            dense
            no-caps
            color="primary"
            icon="add"
            :label="t('lightingIdentify.addChannel')"
            :disable="rows.length >= 8"
            data-testid="identify-channel-add"
            @click="rows.push({ offset: nextOffset(), value: 255 })"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn
            v-close-popup
            flat
            no-caps
            :label="t('common.cancel')"
          />
          <q-btn
            unelevated
            no-caps
            color="primary"
            :label="t('lightingIdentify.saveAndFlash')"
            :disable="!validRows"
            :loading="saving"
            data-testid="identify-channel-save"
            @click="saveChannel"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, toRef, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useLightingIdentify } from '@/composables/useLightingIdentify';
import { useFixtureLibraryStore } from '@/stores/fixtureLibrary';
import { useLightingNetworkStore } from '@/stores/lightingNetwork';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { apiErrorText } from '@/utils/errors';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  jobId: { type: String, required: true },
  // The Lights tab's fixture rows (graph devices), to find the flashing fixture's mode.
  fixtures: { type: Array, default: () => [] },
  // On the stage plot a tap on the fixture itself flashes it (no flash buttons there).
  onPlot: { type: Boolean, default: false },
});
const { t } = useI18n();
const store = useLightingNetworkStore();
const syncStore = useSyncUtilitiesStore();
const library = useFixtureLibraryStore();
const { utility, linkedOld, armed, status, minutes, identify, setArmed, stop } = useLightingIdentify(
  toRef(props, 'jobId'),
);

const minuteOptions = computed(() =>
  [2, 5, 10, 30].map((m) => ({ value: m, label: t('lightingIdentify.minuteOption', { n: m }) })),
);
const error = computed(() => store.identifyErrorFor(props.jobId));

const statusText = computed(() => {
  const s = status.value;
  const until = s.until ? new Date(s.until * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
  return t('lightingIdentify.running', {
    label: s.label || '',
    at: `${s.universe}/${s.address}`,
    link: s.utility_name || '',
    by: s.by || '?',
    until,
  });
});
const mirrorNote = computed(() => {
  const m = status.value.mirrored;
  if (m === 'artnet') return t('lightingIdentify.mirrorArtnet');
  if (m === 'sacn') return '';
  return t('lightingIdentify.mirrorNone');
});

// When a run ends by itself (time ran out, or Link failed), say so once instead of the banner
// just disappearing.
const lastEnded = ref('');
watch(
  () => status.value,
  (now, before) => {
    if (now.active) {
      lastEnded.value = '';
    } else if (before?.active) {
      if (now.error) lastEnded.value = t('lightingIdentify.failed', { error: now.error });
      else if (now.ended === 'time') lastEnded.value = t('lightingIdentify.timeUp');
      else lastEnded.value = '';
    }
  },
);

// --- identify channel for a mode ---
const needsChannel = computed(() => store.identifyNeedsChannel[props.jobId] || null);
const rows = ref([{ offset: 1, value: 255 }]);
const saving = ref(false);
const modeOf = (row) => {
  const type = library.types.find((ty) => ty.id === row?.attributes?.fixture_type_id);
  return type?.modes?.find((m) => m.id === row?.attributes?.fixture_mode_id) || null;
};
const modeName = computed(() => modeOf(needsChannel.value)?.name || '');
const footprint = computed(() => modeOf(needsChannel.value)?.footprint || needsChannel.value?.attributes?.footprint || 512);
const validRows = computed(
  () =>
    rows.value.length > 0 &&
    rows.value.every(
      (r) =>
        Number.isInteger(r.offset) &&
        r.offset >= 1 &&
        r.offset <= footprint.value &&
        Number.isInteger(r.value) &&
        r.value >= 1 &&
        r.value <= 255,
    ) &&
    new Set(rows.value.map((r) => r.offset)).size === rows.value.length,
);
const nextOffset = () => Math.min(footprint.value, Math.max(0, ...rows.value.map((r) => r.offset || 0)) + 1);
function fillRows(row) {
  const saved = modeOf(row)?.identify_channels || [];
  rows.value = saved.length ? saved.map((c) => ({ offset: c.offset, value: c.value })) : [{ offset: 1, value: 255 }];
}
watch(needsChannel, async (row) => {
  if (!row) return;
  fillRows(row);
  if (!modeOf(row)) {
    try {
      await library.fetch({ kind: 'job', id: props.jobId });
      fillRows(row);
    } catch {
      /* keep the default row */
    }
  }
});
// The fixture row of what is flashing now, to change its mode's channels from the banner.
const activeRow = computed(() =>
  status.value.active
    ? props.fixtures.find((f) => f.attributes?.fixture_id === status.value.fixture_id) || null
    : null,
);

async function saveChannel() {
  const row = needsChannel.value;
  const typeId = row?.attributes?.fixture_type_id;
  const modeId = row?.attributes?.fixture_mode_id;
  if (!typeId || !modeId) return;
  saving.value = true;
  try {
    await library.updateMode({ kind: 'job', id: props.jobId }, typeId, modeId, {
      identify_channels: rows.value.map((r) => ({ offset: r.offset, value: r.value })),
    });
    store.identifyNeedsChannel[props.jobId] = null;
    await identify(row);
  } catch (err) {
    store.identifyErrors[props.jobId] = apiErrorText(err);
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  try {
    await Promise.all([
      store.loadIdentify(props.jobId),
      store.links.length ? null : store.loadLinks(),
      syncStore.utilities.length ? null : syncStore.load(),
    ]);
  } catch {
    /* no Link or no access: the bar stays hidden */
  }
});
</script>
