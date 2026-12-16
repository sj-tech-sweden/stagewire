<template>
  <!-- Asked when a plot item that has a channel template is added or duplicated (issue #323).
       The user picks a variant of the company's template (a jazz kit, a metal kit with two kick
       mics ...), unticks channels the gig does not need, or adds the item with no channels, and
       picks the channel list. A dry run of the place endpoint
       (api/app/domains/audio/place_service.py) shows where each channel will go before anything
       is written: an empty channel (from a mixer import, say) is reused first, the rest are added
       after the list. The parent makes the item with the answer in one request (one undo step). -->
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => !v && cancel()"
  >
    <q-card
      :style="$q.screen.lt.sm ? '' : 'width: 560px; max-width: 92vw'"
      data-testid="place-item-dialog"
    >
      <q-card-section class="text-h6">
        {{ t('placeItem.title', { name: itemName }) }}
      </q-card-section>
      <q-card-section class="q-pt-none column q-gutter-sm">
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
                :data-testid="`place-item-tick-${index}`"
              />
            </q-item-section>
            <q-item-section>
              <q-item-label>
                {{ channel.name }}
                <q-badge
                  v-if="channel.stereo"
                  outline
                  color="secondary"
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
                <q-badge
                  :color="placementOf(index).reused.every(Boolean) ? 'positive' : 'grey-7'"
                  :label="placementOf(index).reused.every(Boolean) ? t('placeItem.reused') : t('placeItem.new')"
                />
              </template>
            </q-item-section>
          </q-item>
        </q-list>
        <template v-if="variantId !== NONE && pickedChannels.length">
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
          <div
            v-if="summary"
            class="text-body2"
            data-testid="place-item-summary"
          >
            {{ summary }}
          </div>
          <q-banner
            v-if="preview?.beyond?.length"
            dense
            rounded
            class="bg-warning text-dark"
            data-testid="place-item-beyond"
          >
            {{ t('placeItem.beyond', { numbers: preview.beyond.join(', ') }) }}
          </q-banner>
        </template>
        <div
          v-if="error"
          class="text-negative text-body2"
        >
          {{ error }}
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="t('common.cancel')"
          data-testid="place-item-cancel"
          @click="cancel"
        />
        <q-btn
          color="primary"
          no-caps
          data-edit
          :label="t('placeItem.add')"
          data-testid="place-item-confirm"
          @click="confirm"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';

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
});
// `confirm` gets { channels, variantId, listId } (channels empty = no channels); `cancel` nothing
const emit = defineEmits(['update:modelValue', 'confirm', 'cancel']);
const { t } = useI18n();
const templates = useChannelTemplatesStore();

const variantId = ref(null);
const ticked = ref([]);
const listId = ref(null);
const preview = ref(null);
const error = ref('');

const item = computed(() => templates.item(props.itemType));
const variant = computed(() => item.value?.variants.find((v) => v.id === variantId.value) || null);
const variantOptions = computed(() => [
  ...(item.value?.variants || []).map((v) => ({
    value: v.id,
    label: `${v.name} (${t('placeItem.channelCount', { n: v.channels.length })})`,
  })),
  { value: NONE, label: t('placeItem.noChannels') },
]);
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
    error.value = '';
  },
  { immediate: true },
);
// every channel of a newly picked variant starts ticked
watch(variant, (v) => {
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
