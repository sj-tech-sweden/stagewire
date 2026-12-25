<template>
  <!-- Asked when a plot item that has a channel template is added or duplicated (issue #323).
       The user picks a variant of the company's template (a jazz kit, a metal kit with two kick
       mics ...), unticks channels the gig does not need, or adds the item with no channels, and
       picks the channel list. A dry run of the place endpoint
       (api/app/domains/audio/place_service.py) shows where each channel will go before anything
       is written: an empty channel (from a mixer import, say) is reused first, the rest are added
       after the list. The parent makes the item with the answer in one request (one undo step). -->
  <AppDialog
    :model-value="modelValue"
    :title="t('placeItem.title', { name: itemName })"
    data-testid="place-item-dialog"
    @update:model-value="(v) => !v && cancel()"
  >
    <div class="column q-gutter-sm">
      <q-select
        v-model="variantId"
        dense
        outlined
        emit-value
        map-options
        :options="variantOptions"
        :label="t('placeItem.variant')"
        data-testid="place-item-variant"
      />
      <!-- a choir: how many sing, which "one mic per singer" makes that many channels for -->
      <NumberField
        v-if="isChoir"
        v-model="singers"
        integer
        :min="1"
        :max="CHOIR_MAX"
        :label="t('stagePlot.choir.count')"
        data-testid="place-item-singers"
      />
      <q-list
        v-if="variantId !== NONE && variant"
        bordered
        separator
        class="rounded-borders"
        data-testid="place-item-channels"
      >
        <q-item
          v-for="(channel, index) in variant.channels"
          :key="index"
          tag="label"
          class="place-item-row"
          data-testid="place-item-channel"
        >
          <q-item-section side>
            <q-checkbox
              v-model="ticked[index]"
              :aria-label="channel.name"
              :data-testid="`place-item-tick-${index}`"
            />
          </q-item-section>
          <q-item-section>
            <q-item-label>
              {{ channel.name }}
              <q-badge
                v-if="channel.stereo"
                outline
                color="info"
                class="q-ml-xs"
                :label="t('placeItem.stereo')"
              />
            </q-item-label>
            <q-item-label
              caption
              lines="1"
            >
              {{ channelCaption(channel) }}
            </q-item-label>
          </q-item-section>
          <q-item-section
            side
            data-testid="place-item-number"
          >
            <template v-if="placementOf(index)">
              <span class="text-weight-medium">{{ placementOf(index).numbers.join('/') }}</span>
              <EcStatusChip
                :tone="placementOf(index).reused.every(Boolean) ? 'success' : 'neutral'"
                :label="placementOf(index).reused.every(Boolean) ? t('placeItem.reused') : t('placeItem.new')"
              />
            </template>
          </q-item-section>
        </q-item>
      </q-list>
      <template v-if="(variantId !== NONE && pickedChannels.length) || freeChannels.length">
        <q-select
          v-if="lists.length"
          v-model="listId"
          dense
          outlined
          emit-value
          map-options
          :options="lists"
          :label="t('placeItem.list')"
          data-testid="place-item-list"
        />
        <div
          v-else
          class="text-caption text-grey"
          data-testid="place-item-new-list"
        >
          {{ t('placeItem.newList', { name: NEW_LIST }) }}
        </div>
        <!-- Channels the list already has, on no item yet (a rider typed in first, a mixer import):
             tie them to the new item instead of making new ones. With no template variant this is
             the only way to give the item channels here. -->
        <q-select
          v-if="listFree.length"
          v-model="existing"
          dense
          outlined
          multiple
          use-chips
          emit-value
          map-options
          :options="listFree"
          :label="t('placeItem.existing')"
          :hint="t('placeItem.existingHint')"
          data-testid="place-item-existing"
        />
        <div
          v-if="summary && variantId !== NONE && pickedChannels.length"
          class="text-body2"
          data-testid="place-item-summary"
        >
          {{ summary }}
        </div>
        <EcBanner
          v-if="preview?.beyond?.length"
          tone="warning"
          data-testid="place-item-beyond"
          :text="t('placeItem.beyond', { numbers: preview.beyond.join(', ') })"
        />
      </template>
      <div
        v-if="error"
        class="text-negative text-body2"
      >
        {{ error }}
      </div>
    </div>
    <template #actions>
      <q-btn
        flat
        no-caps
        :label="t('common.cancel')"
        data-testid="place-item-cancel"
        @click="cancel"
      />
      <q-btn
        unelevated
        color="primary"
        no-caps
        data-edit
        :label="t('placeItem.add')"
        data-testid="place-item-confirm"
        @click="confirm"
      />
    </template>
  </AppDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import AppDialog from '@/components/AppDialog.vue';
import NumberField from '@/components/NumberField.vue';
import { CHOIR_MAX } from '@/utils/choir';

// "No channels" is offered as one more variant, so the choice is one tap on a phone too
const NONE = '__none__';
// what the server calls a list it makes for a job that has none (PlaceItem.list_name)
const NEW_LIST = 'Inputs';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // `/jobs/<id>`: where the place endpoint lives
  root: { type: String, required: true },
  itemType: { type: String, default: '' },
  itemName: { type: String, default: '' },
  // the job's channel lists as select options ({ value: id, label })
  lists: { type: Array, default: () => [] },
  initialListId: { type: String, default: null },
  // a duplicate starts on the original's variant; null = the template's default
  initialVariant: { type: String, default: null },
  // channels in the job's lists that are on no item: { value: legacy id, label, listId }
  freeChannels: { type: Array, default: () => [] },
});
// `confirm` gets { channels, variantId, listId, existing } (channels empty = no new channels;
// existing = legacy ids of free channels to link as well); `cancel` nothing
const emit = defineEmits(['update:modelValue', 'confirm', 'cancel']);
const { t } = useI18n();
const templates = useChannelTemplatesStore();

const variantId = ref(null);
const ticked = ref([]);
const listId = ref(null);
const preview = ref(null);
const error = ref('');
const existing = ref([]);

// A choir also offers one mic per singer (Samuel, 2026-12-25), which is not a stored template
// variant: its channels follow the headcount typed here ("Choir 1" ... "Choir N").
const PER_SINGER = 'per_singer';
const isChoir = computed(() => props.itemType === 'choir');
const singers = ref(12);
const perSinger = computed(() =>
  isChoir.value
    ? {
        id: PER_SINGER,
        name: t('placeItem.perSinger'),
        channels: Array.from({ length: Math.max(1, Math.min(CHOIR_MAX, Number(singers.value) || 1)) }, (_, i) => ({
          name: `Choir ${i + 1}`,
          input_type: 'microphone',
          phantom_power: false,
          stereo: false,
        })),
      }
    : null,
);
const item = computed(() => {
  const stored = templates.item(props.itemType);
  if (!stored || !perSinger.value) return stored;
  return { ...stored, variants: [...stored.variants, perSinger.value] };
});
const variant = computed(() => item.value?.variants.find((v) => v.id === variantId.value) || null);
const variantOptions = computed(() => [
  ...(item.value?.variants || []).map((v) => ({
    value: v.id,
    label: `${v.name} (${t('placeItem.channelCount', { n: v.channels.length })})`,
  })),
  { value: NONE, label: t('placeItem.noChannels') },
]);
const listFree = computed(() =>
  props.freeChannels.filter((c) => !listId.value || !c.listId || String(c.listId) === String(listId.value)),
);
// a picked channel of another list drops out when the list changes
watch(listFree, (free) => {
  const ok = new Set(free.map((c) => c.value));
  existing.value = existing.value.filter((v) => ok.has(v));
});
// Picking existing channels usually means "these instead of new ones": the first pick switches to
// no new channels (a variant can still be picked again to have both)
watch(existing, (now, before) => {
  if (now.length && !before.length) variantId.value = NONE;
});
const pickedChannels = computed(() =>
  variantId.value === NONE ? [] : (variant.value?.channels || []).filter((_, i) => ticked.value[i]),
);

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    const known = item.value?.variants.some((v) => v.id === props.initialVariant);
    variantId.value = known ? props.initialVariant : templates.defaultVariant(props.itemType)?.id || NONE;
    // every channel starts ticked on each open (watch(variant) below does not fire when the same
    // variant object is picked again, so last time's unticks would otherwise carry over)
    ticked.value = (variant.value?.channels || []).map(() => true);
    const ids = props.lists.map((o) => o.value);
    listId.value = ids.includes(props.initialListId) ? props.initialListId : ids[0] || null;
    existing.value = [];
    singers.value = 12;
    error.value = '';
  },
  { immediate: true },
);
// every channel of a newly picked variant starts ticked (a new headcount re-ticks per singer)
watch(variant, (v, before) => {
  if (v?.id === PER_SINGER && before?.id === PER_SINGER && v.channels.length === before.channels.length) return;
  ticked.value = (v?.channels || []).map(() => true);
});

function channelCaption(channel) {
  const parts = [t(`placeItem.input.${channel.input_type}`)];
  if (channel.phantom_power) parts.push('48V');
  if (channel.mic_name) parts.push(channel.mic_name);
  return parts.join(' · ');
}

// The dry run: where each ticked channel would go. A newer answer always wins (`asked`).
let asked = 0;
watch(
  [pickedChannels, listId, () => props.modelValue],
  async () => {
    preview.value = null;
    if (!props.modelValue || !pickedChannels.value.length) return;
    const mine = ++asked;
    try {
      const { data } = await api.post(`${props.root}/plot-items`, {
        list_id: listId.value,
        channels: pickedChannels.value,
        dry_run: true,
      });
      if (mine === asked) {
        preview.value = data;
        error.value = '';
      }
    } catch (err) {
      if (mine === asked) error.value = apiErrorText(err);
    }
  },
  { deep: true },
);

// the dry run lists the ticked channels in order; map a row of the variant to its answer
function placementOf(index) {
  if (!preview.value || !ticked.value[index]) return null;
  const position = ticked.value.slice(0, index).filter(Boolean).length;
  return preview.value.channels[position] || null;
}

const summary = computed(() => {
  if (!preview.value) return '';
  const legs = preview.value.channels.flatMap((c) => c.reused);
  return t('placeItem.summary', {
    reused: legs.filter(Boolean).length,
    created: legs.filter((r) => !r).length,
  });
});

function confirm() {
  emit('confirm', {
    channels: pickedChannels.value,
    variantId: variantId.value === NONE ? null : variantId.value,
    listId: listId.value,
    existing: [...existing.value],
    ...(isChoir.value ? { singers: Math.max(1, Math.min(CHOIR_MAX, Number(singers.value) || 1)) } : {}),
  });
  emit('update:modelValue', false);
}

function cancel() {
  emit('cancel');
  emit('update:modelValue', false);
}
</script>

<style scoped>
/* a whole row is the tap target for its tick (AGENTS.md §10) */
.place-item-row {
  min-height: 48px;
}
</style>
