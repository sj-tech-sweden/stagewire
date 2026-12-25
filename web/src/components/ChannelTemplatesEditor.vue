<template>
  <!-- The company's channel templates (issue #323), edited by admins in Settings. One card per item
       type (drum kit, keyboard, performer, mic ...); each has variants (one is the default) and a
       variant is an ordered list of channels: name, input type, 48V, stereo and a mic model, typed
       or picked from Stockwire Rental. Cards and stacked fields instead of a table, so the editor
       works on a phone (AGENTS.md §10). Saving sends the whole set; the server checks it (one
       default per item, unique ids) and every open client gets it live. -->
  <div data-testid="channel-templates-editor">
    <div class="row items-center q-gutter-sm q-mb-sm">
      <div class="text-subtitle1 col">
        {{ t('channelTemplates.title') }}
      </div>
      <q-btn
        flat
        no-caps
        icon="restart_alt"
        :label="t('channelTemplates.reset')"
        data-testid="channel-templates-reset"
        @click="confirmReset"
      />
      <q-btn
        color="primary"
        no-caps
        :label="t('app.actions.save')"
        :loading="saving"
        :disable="!dirty"
        data-testid="channel-templates-save"
        @click="save"
      />
    </div>
    <div class="text-caption text-grey q-mb-md">
      {{ t('channelTemplates.help') }}
    </div>
    <q-select
      v-model="itemType"
      dense
      outlined
      emit-value
      map-options
      :options="itemOptions"
      :label="t('channelTemplates.item')"
      class="q-mb-md"
      style="max-width: 420px"
      data-testid="channel-templates-item"
    />
    <template v-if="current">
      <q-card
        v-for="(variant, vIndex) in current.variants"
        :key="vIndex"
        flat
        bordered
        class="q-mb-md"
        data-testid="channel-template-variant"
      >
        <q-card-section class="row items-center q-col-gutter-sm">
          <q-input
            v-model="variant.name"
            dense
            outlined
            :label="t('channelTemplates.variantName')"
            class="col-12 col-sm-5"
            data-testid="channel-template-variant-name"
            @update:model-value="touch"
          />
          <q-radio
            :model-value="defaultIndex"
            :val="vIndex"
            :label="t('channelTemplates.default')"
            class="col-auto"
            data-testid="channel-template-default"
            @update:model-value="setDefault(vIndex)"
          />
          <q-space />
          <q-btn
            flat
            round
            icon="delete"
            data-edit
            :disable="current.variants.length < 2"
            :aria-label="t('channelTemplates.removeVariant')"
            data-testid="channel-template-variant-remove"
            @click="removeVariant(vIndex)"
          />
        </q-card-section>
        <q-separator />
        <q-list separator>
          <q-item
            v-for="(channel, cIndex) in variant.channels"
            :key="cIndex"
            class="column q-py-sm"
            data-testid="channel-template-channel"
          >
            <div class="row items-center q-col-gutter-sm">
              <q-input
                v-model="channel.name"
                dense
                outlined
                :label="t('channelTemplates.channelName')"
                class="col-12 col-sm-3"
                data-testid="channel-template-channel-name"
                @update:model-value="touch"
              />
              <q-select
                v-model="channel.input_type"
                dense
                outlined
                emit-value
                map-options
                :options="inputOptions"
                :label="t('channelTemplates.inputType')"
                class="col-6 col-sm-2"
                @update:model-value="touch"
              />
              <StockwireProductPicker
                :model-value="micValue(channel)"
                gear-type="microphone"
                :label="t('channelTemplates.mic')"
                :hint="''"
                class="col-6 col-sm-3"
                data-testid="channel-template-mic"
                @update:model-value="(p) => setMic(channel, p)"
              />
              <q-checkbox
                v-model="channel.phantom_power"
                label="48V"
                class="col-auto"
                @update:model-value="touch"
              />
              <q-checkbox
                v-model="channel.stereo"
                :label="t('placeItem.stereo')"
                class="col-auto"
                @update:model-value="touch"
              />
              <q-space />
              <div class="col-auto row no-wrap">
                <q-btn
                  flat
                  round
                  icon="arrow_upward"
                  data-edit
                  :disable="cIndex === 0"
                  :aria-label="t('channelTemplates.up')"
                  @click="moveChannel(variant, cIndex, -1)"
                />
                <q-btn
                  flat
                  round
                  icon="arrow_downward"
                  data-edit
                  :disable="cIndex === variant.channels.length - 1"
                  :aria-label="t('channelTemplates.down')"
                  @click="moveChannel(variant, cIndex, 1)"
                />
                <q-btn
                  flat
                  round
                  icon="close"
                  :aria-label="t('channelTemplates.removeChannel')"
                  data-testid="channel-template-channel-remove"
                  @click="removeChannel(variant, cIndex)"
                />
              </div>
            </div>
          </q-item>
        </q-list>
        <q-card-actions>
          <q-btn
            flat
            no-caps
            icon="add"
            data-edit
            :label="t('channelTemplates.addChannel')"
            data-testid="channel-template-add-channel"
            @click="addChannel(variant)"
          />
        </q-card-actions>
      </q-card>
      <q-btn
        outline
        color="primary"
        no-caps
        icon="add"
        data-edit
        :label="t('channelTemplates.addVariant')"
        data-testid="channel-template-add-variant"
        @click="addVariant"
      />
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { useConfirm } from '@/composables/useConfirm';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import { useChannelTemplatesStore } from '@/stores/channelTemplates';
import { presetById } from '@/utils/stagePlotPresets';
import { GEAR_ELEMENTS, OBJECT_TYPES } from '@/utils/plotObjects';
import { apiErrorText } from '@/utils/errors';

const { t } = useI18n();
const $q = useQuasar();
const confirm = useConfirm();
const store = useChannelTemplatesStore();

// The editor works on a copy; `dirty` is set by any edit and cleared by save/reset. While the copy
// is clean, a live update from another admin replaces it (the copy follows the server).
const draft = ref([]);
const dirty = ref(false);
const saving = ref(false);
const itemType = ref('drum_kit');

function fromStore() {
  draft.value = JSON.parse(JSON.stringify(store.items));
  dirty.value = false;
}
onMounted(async () => {
  try {
    await store.ensureLoaded();
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
  fromStore();
});
// A save by another admin while this draft has edits is not merged (the set is saved whole):
// say so, so this admin knows saving will replace it and can reload instead.
watch(
  () => store.items,
  () => {
    if (!dirty.value) fromStore();
    else if (!saving.value) $q.notify({ type: 'warning', message: t('channelTemplates.changedElsewhere') });
  },
);
const touch = () => {
  dirty.value = true;
};

// the item's name as the plot shows it: a preset, a mic/DI gear type, or a plot object
function itemLabel(type) {
  const preset = presetById(type);
  if (preset) return t(preset.labelKey);
  const known = [...GEAR_ELEMENTS, ...OBJECT_TYPES].find((o) => o.type === type);
  return known?.labelKey ? t(known.labelKey, known.label || type) : known?.label || type;
}
const itemOptions = computed(() =>
  draft.value.map((item) => ({ value: item.item_type, label: itemLabel(item.item_type) })),
);
const current = computed(() => draft.value.find((item) => item.item_type === itemType.value) || null);
const defaultIndex = computed(() => current.value?.variants.findIndex((v) => v.default) ?? -1);
const inputOptions = computed(() =>
  ['microphone', 'di', 'wireless'].map((value) => ({ value, label: t(`placeItem.input.${value}`) })),
);

function setDefault(index) {
  current.value.variants.forEach((v, i) => {
    v.default = i === index;
  });
  touch();
}

// a variant id is a slug the server checks; it is made from the name and kept unique per item
function variantId(name, taken) {
  const base = (name || 'variant')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'variant';
  let id = base;
  for (let n = 2; taken.has(id); n += 1) id = `${base}-${n}`;
  return id;
}
function addVariant() {
  const variants = current.value.variants;
  const name = t('channelTemplates.newVariant');
  variants.push({
    id: variantId(name, new Set(variants.map((v) => v.id))),
    name,
    default: !variants.length,
    channels: [],
  });
  touch();
}
function removeVariant(index) {
  const variants = current.value.variants;
  const [gone] = variants.splice(index, 1);
  if (gone.default && variants.length) variants[0].default = true;
  touch();
}
function addChannel(variant) {
  variant.channels.push({
    name: '',
    input_type: 'microphone',
    phantom_power: false,
    stereo: false,
    mic_name: '',
    mic_product_id: null,
  });
  touch();
}
function removeChannel(variant, index) {
  variant.channels.splice(index, 1);
  touch();
}
function moveChannel(variant, index, step) {
  const [channel] = variant.channels.splice(index, 1);
  variant.channels.splice(index + step, 0, channel);
  touch();
}

// The picker's value is a product ({ id, name }); a typed name (no Stockwire product) is kept as
// text only. Without the integration the picker offers the typed name, so this works offline too.
const micValue = (channel) =>
  channel.mic_name ? { id: channel.mic_product_id, name: channel.mic_name } : null;
function setMic(channel, product) {
  channel.mic_name = product?.name || '';
  channel.mic_product_id = product?.id != null && !product.__freetext ? String(product.id) : null;
  touch();
}

async function save() {
  saving.value = true;
  try {
    await store.save(draft.value);
    fromStore();
    $q.notify({ type: 'positive', message: t('channelTemplates.saved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  } finally {
    saving.value = false;
  }
}

function confirmReset() {
  confirm({
    title: t('channelTemplates.reset'),
    message: t('channelTemplates.resetQuestion'),
    okLabel: t('channelTemplates.reset'),
    danger: true,
  }).onOk(async () => {
    try {
      await store.reset();
      fromStore();
    } catch (err) {
      $q.notify({ type: 'negative', message: apiErrorText(err) });
    }
  });
}
</script>
