<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card class="channel-edit-card">
      <q-card-section class="row items-center q-pb-none">
        <div class="text-h6">
          {{ t('channels.editChannel') }}
        </div>
        <q-space />
        <q-btn
          icon="close"
          flat
          round
          dense
          @click="emit('update:modelValue', false)"
        />
      </q-card-section>

      <q-card-section
        v-if="channel"
        class="q-pt-none q-gutter-sm"
      >
        <div class="row q-col-gutter-sm">
          <q-input
            :model-value="channel.attributes.channel_number"
            type="number"
            class="col-6 col-sm-3"
            dense
            outlined
            :label="t('channels.fieldChannelNumber')"
            data-testid="channel-edit-number"
            @change="(v) => (form.channel_number = v === '' || v == null ? null : Number(v))"
          />
          <q-input
            v-model="form.name"
            class="col-12 col-sm-9"
            dense
            outlined
            :label="t('channels.fieldSource')"
            data-testid="channel-edit-name"
          />
        </div>

        <q-select
          v-model="form.input_type"
          dense
          outlined
          clearable
          emit-value
          map-options
          :options="inputTypes"
          :label="t('workspace.colKind')"
          data-testid="channel-edit-kind"
        />

        <StockwireProductPicker
          :model-value="sourceOfForm"
          own
          :local-items="gearItems"
          :label="t('channels.fieldDevice')"
          :hint="''"
          @update:model-value="onPickSource"
        />

        <StockwireProductPicker
          :model-value="standOfForm"
          gear-type="stand"
          own
          :label="t('stockwire.selectStand')"
          :hint="''"
          @update:model-value="onPickStand"
        />

        <div class="row q-col-gutter-sm">
          <q-select
            v-model="form.instrument_group"
            class="col-12 col-sm-6"
            dense
            outlined
            emit-value
            map-options
            :options="groupOptions"
            :label="t('channels.instrumentGroup')"
            data-testid="channel-edit-group"
          />
          <q-input
            v-model="form.performer_name"
            class="col-12 col-sm-6"
            dense
            outlined
            :label="t('channels.fieldPerformer')"
            data-testid="channel-edit-performer"
          />
        </div>

        <div class="row items-center q-gutter-sm">
          <q-checkbox
            :model-value="!!form.phantom_power"
            :disable="channel.attributes.stereo_link_role === 'secondary'"
            :label="t('channels.fieldPhantom')"
            data-testid="channel-edit-phantom"
            @update:model-value="(v) => (form.phantom_power = v)"
          />
          <q-checkbox
            :model-value="!!form.stereo"
            :label="t('channels.fieldStereo')"
            data-testid="channel-edit-stereo"
            @update:model-value="(v) => (form.stereo = v)"
          />
          <q-chip
            v-if="stereoViewOf(channel).linked"
            dense
            color="primary"
            text-color="white"
            size="sm"
          >
            {{ stereoViewOf(channel).isL ? "L" : "R" }}
          </q-chip>
        </div>

        <div class="row items-center q-gutter-xs">
          <span class="text-caption">{{ t('channels.fieldColor') }}</span>
          <q-btn
            dense
            flat
            no-caps
            round
            size="sm"
            class="channel-edit-swatch"
            :class="{ 'channel-swatch--unset': !form.color_code }"
            :style="swatchStyle(form.color_code)"
            :icon="!form.color_code ? 'palette' : undefined"
            :disable="channel.attributes.stereo_link_role === 'secondary'"
            :aria-label="t('workspace.colourPick')"
            data-testid="channel-edit-colour"
          >
            <q-popup-proxy v-if="channel.attributes.stereo_link_role !== 'secondary'">
              <q-card
                class="q-pa-sm"
                style="width: 260px"
              >
                <div class="row q-gutter-xs q-mb-sm">
                  <q-btn
                    v-for="preset in PRESET_COLOURS"
                    :key="preset"
                    dense
                    unelevated
                    round
                    size="sm"
                    :style="{ background: preset }"
                    :aria-label="preset"
                    @click="form.color_code = preset"
                  />
                </div>
                <q-color
                  v-model="form.color_code"
                  format-model="hex"
                  no-header
                  no-footer
                  default-view="spectrum"
                  flat
                />
                <q-btn
                  v-close-popup
                  flat
                  dense
                  no-caps
                  icon="format_color_reset"
                  data-edit
                  :label="t('workspace.colourClear')"
                  :disable="!form.color_code"
                  @click="form.color_code = null"
                />
              </q-card>
            </q-popup-proxy>
          </q-btn>
        </div>

        <template v-if="form.input_type === 'wireless'">
          <div class="text-subtitle2 q-mt-md">
            {{ t('channels.wirelessDetails') }}
          </div>
          <!-- These planning fields used to be bare children of the q-gutter-sm section,
               so they sat tighter than every other group in the dialog. Give them the
               same explicit margins as the Shure block below. -->
          <q-input
            v-model="form.wireless_pack"
            class="q-mt-sm"
            dense
            outlined
            :label="t('channels.fieldWirelessPack')"
            data-testid="channel-edit-wireless-pack"
          />
          <div class="row q-col-gutter-sm q-mt-sm">
            <q-input
              v-model="form.wireless_frequency_mhz"
              class="col-6"
              dense
              outlined
              type="number"
              step="0.001"
              :label="t('channels.fieldWirelessFrequencyMhz')"
              data-testid="channel-edit-wireless-freq"
            />
            <q-input
              v-model="form.wireless_group"
              class="col-3"
              dense
              outlined
              :label="t('channels.fieldWirelessGroup')"
              data-testid="channel-edit-wireless-group"
            />
            <q-input
              v-model="form.wireless_channel"
              class="col-3"
              dense
              outlined
              :label="t('channels.fieldWirelessChannel')"
              data-testid="channel-edit-wireless-channel"
            />
          </div>

          <!-- Shure wireless receiver (issue #198). The receiver binding and CHAN_NAME policy are
               job-scoped data written through dedicated endpoints, not part of the generic channel
               attribute diff this dialog emits. Mixing Station scribble-strip "Live names" is a
               separate per-list switch, so the Shure name mode here is fully independent of it. -->
          <template v-if="shureEnabled">
            <q-separator class="q-my-md" />
            <div class="text-subtitle2">
              {{ t('shure.title') }}
            </div>

            <div class="row q-col-gutter-sm items-center q-mt-xs">
              <q-select
                v-model="shure.receiver_id"
                class="col-12 col-sm-8"
                :options="receiverOptions"
                :label="t('shure.receiver')"
                :loading="shureLoading"
                dense
                outlined
                clearable
                emit-value
                map-options
                data-testid="shure-receiver"
                @update:model-value="onReceiverSelect"
              />
              <q-btn
                class="col-12 col-sm-4"
                outline
                no-caps
                color="primary"
                icon="add"
                data-edit
                :label="t('shure.addReceiver')"
                data-testid="shure-receiver-add"
                @click="openNewReceiver"
              />
            </div>

            <!-- Receiver slot picker (issue #198): a row of buttons, one per receiver channel.
                 Each shows who already occupies it; a new binding defaults to the next empty
                 slot. Slots taken by another channel are disabled. -->
            <div
              v-if="shure.receiver_id"
              class="q-mt-sm"
              data-testid="shure-receiver-slots"
            >
              <div class="text-caption text-grey-7 q-mb-xs">
                {{ t('shure.receiverChannel') }}
              </div>
              <div class="row q-gutter-xs wrap">
                <q-btn
                  v-for="slot in slotOptions"
                  :key="slot.n"
                  dense
                  no-caps
                  :color="shure.receiver_channel === slot.n ? 'primary' : 'grey-3'"
                  :text-color="shure.receiver_channel === slot.n ? 'white' : 'dark'"
                  :disable="slot.taken && shure.receiver_channel !== slot.n"
                  :data-testid="`shure-receiver-channel-${slot.n}`"
                  @click="shure.receiver_channel = slot.n"
                >
                  <div class="column items-start q-px-xs">
                    <span>{{ slot.n }}</span>
                    <span
                      v-if="slot.label"
                      class="text-caption"
                    >{{ slot.label }}</span>
                  </div>
                </q-btn>
              </div>
              <div
                v-if="!slotOptions.length"
                class="text-caption text-grey-7"
              >
                {{ t('shure.noSlots') }}
              </div>
            </div>

            <q-select
              v-model="shure.name_mode"
              class="q-mt-sm"
              :options="nameModeOptions"
              :label="t('shure.nameMode')"
              dense
              outlined
              emit-value
              map-options
              data-testid="shure-name-mode"
            />
            <!-- Explains the deliberate independence from the console's live-name sync. -->
            <div class="text-caption text-grey-7 q-mt-xs">
              {{ t('shure.hintMixingStationIndependent') }}
            </div>

            <q-input
              v-if="shure.name_mode === 'static_patch'"
              v-model="shure.static_label"
              class="q-mt-sm"
              :label="t('shure.staticLabel')"
              :hint="t('shure.staticLabelHint')"
              dense
              outlined
              data-testid="shure-static-label"
            />
            <!-- dynamic_performer has no static label to explain, so spell out what CHAN_NAME
                 actually changes here too: the receiver display, never the transmitter screen. -->
            <div
              v-if="shure.name_mode === 'dynamic_performer'"
              class="text-caption text-grey-7 q-mt-xs"
            >
              {{ t('shure.hintReceiverDisplay') }}
            </div>
          </template>
        </template>

        <div class="text-subtitle2 q-mt-sm">
          {{ t('channels.fieldNotes') }}
        </div>
        <div class="row items-start q-gutter-xs">
          <NotesDisplay
            v-if="form.notes"
            class="col"
            :notes="form.notes"
            :rows="4"
          />
          <q-btn
            dense
            flat
            no-caps
            size="sm"
            :icon="form.notes ? 'edit' : 'add'"
            :label="form.notes ? undefined : t('channels.fieldNotes')"
            :aria-label="t('workspace.editNotes')"
            data-testid="channel-edit-notes"
            @click="notesOpen = true"
          />
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn
          flat
          :label="t('workspace.cancel')"
          @click="emit('update:modelValue', false)"
        />
        <q-btn
          color="primary"
          unelevated
          :loading="shureSaving"
          :label="t('workspace.save')"
          data-testid="channel-edit-save"
          @click="onSave"
        />
      </q-card-actions>

      <MarkdownEditorDialog
        v-model="notesOpen"
        :title="t('channels.fieldNotes')"
        :value="form.notes || ''"
        @save="(text) => (form.notes = text)"
      />

      <!-- Inline "Add receiver" modal (issue #198). Creating a Shure receiver is a job-scoped
           endpoint, so it gets a small nested dialog rather than another page; it maximizes on
           phones like the parent editor (AGENTS.md §10). -->
      <q-dialog
        v-model="newReceiverOpen"
        :maximized="$q.screen.lt.sm"
        data-testid="shure-receiver-dialog"
      >
        <q-card style="min-width: 320px; max-width: 100vw">
          <q-card-section class="row items-center q-pb-none">
            <div class="text-h6">
              {{ t('shure.newReceiver') }}
            </div>
            <q-space />
            <q-btn
              icon="close"
              flat
              round
              dense
              @click="newReceiverOpen = false"
            />
          </q-card-section>
          <q-card-section class="q-gutter-sm">
            <!-- Phase 2 (issue #198): a receiver can be prefilled from a Stockwire product or
                 a model/RF-band preset. Both are only STARTING DEFAULTS — every field below
                 stays editable, and the preset picker lets an operator add a missing one. -->
            <StockwireProductPicker
              :model-value="stockwirePick"
              :label="t('shure.fromStockwire')"
              :hint="t('shure.fromStockwireHint')"
              data-testid="shure-receiver-stockwire"
              @update:model-value="onStockwirePick"
            />
            <!-- Two SEPARATE pickers (issue #198): a model supplies the channel count and
                 Dante/encryption defaults, an RF band supplies only the band code. Both can
                 be extended by typing a new value or with the + button. -->
            <div class="row items-center q-gutter-sm">
              <q-select
                v-model="selectedModelId"
                :options="modelOptions"
                option-label="label"
                option-value="id"
                emit-value
                map-options
                use-input
                clearable
                dense
                outlined
                class="col"
                :label="t('shure.presetModel')"
                :hint="t('shure.presetModelHint')"
                data-testid="shure-receiver-model-preset"
                @new-value="onNewModel"
              />
              <q-btn
                flat
                round
                dense
                icon="add"
                data-edit
                :aria-label="t('shure.addModel')"
                data-testid="shure-receiver-add-model-preset"
                @click="openNewPreset('model')"
              />
            </div>
            <div class="row items-center q-gutter-sm">
              <q-select
                v-model="selectedBandId"
                :options="bandOptions"
                option-label="label"
                option-value="id"
                emit-value
                map-options
                use-input
                clearable
                dense
                outlined
                class="col"
                :label="t('shure.presetBand')"
                :hint="t('shure.presetBandHint')"
                data-testid="shure-receiver-band-preset"
                @new-value="onNewBand"
              />
              <q-btn
                flat
                round
                dense
                icon="add"
                data-edit
                :aria-label="t('shure.addBand')"
                data-testid="shure-receiver-add-band-preset"
                @click="openNewPreset('band')"
              />
            </div>
            <q-input
              v-model="newReceiver.name"
              dense
              outlined
              :label="t('shure.name')"
              data-testid="shure-receiver-name"
            />
            <q-input
              v-model="newReceiver.model"
              dense
              outlined
              :label="t('shure.model')"
              data-testid="shure-receiver-model"
            />
            <q-input
              v-model="newReceiver.ip"
              dense
              outlined
              :label="t('shure.ip')"
              data-testid="shure-receiver-ip"
            />
            <q-input
              v-model="newReceiver.rf_band"
              dense
              outlined
              :label="t('shure.rfBand')"
              data-testid="shure-receiver-band"
            />
            <q-input
              v-model.number="newReceiver.channel_count"
              type="number"
              :min="1"
              dense
              outlined
              :label="t('shure.channelCount')"
              data-testid="shure-receiver-count"
            />
            <q-toggle
              v-model="newReceiver.dante"
              :label="t('shure.dante')"
              data-testid="shure-receiver-dante"
            />
            <q-toggle
              v-model="newReceiver.encryption"
              :label="t('shure.encryption')"
              data-testid="shure-receiver-encryption"
            />
            <q-separator class="q-mt-md q-mb-md" />
            <!-- Phase 3: scan the LAN and add a discovered receiver in one tap. This dialog
                 has jobId/listId, so the panel can create the receiver here. -->
            <ShureDiscoveryPanel
              :job-id="jobId"
              :list-id="listId"
              :receivers="receivers"
              :manual="false"
              @added="onDiscoveredReceiverAdded"
            />
          </q-card-section>
          <q-card-actions align="right">
            <q-btn
              flat
              :label="t('workspace.cancel')"
              @click="newReceiverOpen = false"
            />
            <q-btn
              color="primary"
              unelevated
              :loading="newReceiverSaving"
              :label="t('shure.save')"
              data-testid="shure-receiver-save"
              @click="saveNewReceiver"
            />
          </q-card-actions>
        </q-card>
      </q-dialog>

      <!-- A missing model/band can be typed straight into the preset select (which opens this
           with the typed model pre-filled) or added with the + button. Sibling of the receiver
           dialog, not nested inside it, so Quasar never stacks three dialogs. -->
      <q-dialog
        v-model="newPresetOpen"
        :maximized="$q.screen.lt.sm"
        data-testid="shure-preset-dialog"
      >
        <q-card style="min-width: 320px; max-width: 100vw">
          <q-card-section class="row items-center q-pb-none">
            <div class="text-h6">
              {{ newPresetKind === 'band' ? t('shure.newBand') : t('shure.newPreset') }}
            </div>
            <q-space />
            <q-btn
              icon="close"
              flat
              round
              dense
              @click="cancelNewPreset"
            />
          </q-card-section>
          <q-card-section class="q-gutter-sm">
            <q-input
              v-if="newPresetKind === 'model'"
              v-model="newPreset.model"
              dense
              outlined
              :label="t('shure.model')"
              data-testid="shure-preset-model"
            />
            <q-input
              v-if="newPresetKind === 'band'"
              v-model="newPreset.code"
              dense
              outlined
              :label="t('shure.bandCode')"
              data-testid="shure-preset-band"
            />
            <template v-if="newPresetKind === 'model'">
              <q-input
                v-model.number="newPreset.channel_count"
                type="number"
                :min="1"
                dense
                outlined
                :label="t('shure.channelCount')"
                data-testid="shure-preset-count"
              />
              <q-toggle
                v-model="newPreset.dante"
                :label="t('shure.dante')"
                data-testid="shure-preset-dante"
              />
              <q-toggle
                v-model="newPreset.encryption"
                :label="t('shure.encryption')"
                data-testid="shure-preset-encryption"
              />
            </template>
          </q-card-section>
          <q-card-actions align="right">
            <q-btn
              flat
              :label="t('workspace.cancel')"
              @click="cancelNewPreset"
            />
            <q-btn
              color="primary"
              unelevated
              :loading="newPresetSaving"
              :label="t('shure.save')"
              data-testid="shure-preset-save"
              @click="saveNewPreset"
            />
          </q-card-actions>
        </q-card>
      </q-dialog>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import StockwireProductPicker from '@/components/StockwireProductPicker.vue';
import ShureDiscoveryPanel from '@/components/ShureDiscoveryPanel.vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import MarkdownEditorDialog from '@/components/MarkdownEditorDialog.vue';
import { INSTRUMENT_GROUP_KEYS } from '@/utils/instrumentGroups';
import { PRESET_COLOURS, colourToHex, normalizeHex, readableTextColour } from '@/utils/colour';
import { applyShureModel, applyShureBand, receiverFromStockwireProduct } from '@/utils/shureReceiverPresets';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useStockwireStore } from '@/stores/stockwire';
import { useShureReceiverPresetsStore } from '@/stores/shureReceiverPresets';

// A consolidated editor for one sound channel-list row: it exposes the channel's full attribute set
// (kind, source mic/stand, instrument group, performer, 48V, stereo, colour, wireless block and
// notes) in one modal instead of the cramped inline card expansion. It emits a diff that the parent
// applies through the same graph save / stereo-link paths, so realtime sync is unchanged.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  channel: { type: Object, default: null },
  gearItems: { type: Array, default: () => [] },
  // Shure routing is job-scoped (a venue base rig has no Shure receivers). When these are empty
  // the Shure subsection is hidden and no routing request is made.
  jobId: { type: String, default: '' },
  listId: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'save', 'set-stereo']);
const { t } = useI18n();
const $q = useQuasar();
const stockwireStore = useStockwireStore();
const shurePresets = useShureReceiverPresetsStore();

const inputTypes = ['microphone', 'di', 'wireless', 'fxReturn'].map((v) => ({
  value: v,
  label: t(`channels.type.${v}`),
}));
const groupOptions = INSTRUMENT_GROUP_KEYS.map((v) => ({
  value: v,
  label: t(`channels.instrumentGroups.${v}`),
}));

const notesOpen = ref(false);
const form = ref(channelForm());

function channelForm() {
  const ch = props.channel;
  const a = ch?.attributes || {};
  return {
    name: ch?.name ?? '',
    channel_number: a.channel_number ?? null,
    input_type: a.input_type ?? null,
    source_label: a.source_label ?? null,
    stockwire_product_id: a.stockwire_product_id ?? null,
    stockwire_product_name: a.stockwire_product_name ?? null,
    stand_product_id: a.stand_product_id ?? null,
    stand_product_name: a.stand_product_name ?? null,
    instrument_group: a.instrument_group ?? 'other',
    performer_name: a.performer_name ?? null,
    phantom_power: !!a.phantom_power,
    stereo: !!a.stereo,
    color_code: a.color_code ?? null,
    wireless_pack: a.wireless_pack ?? null,
    wireless_frequency_mhz: a.wireless_frequency_mhz ?? null,
    wireless_group: a.wireless_group ?? null,
    wireless_channel: a.wireless_channel ?? null,
    notes: ch?.notes ?? '',
  };
}

// --- Shure wireless receiver (issue #198) -----------------------------------------------------
// The receiver binding and the CHAN_NAME policy are job-scoped and live on dedicated endpoints,
// not in the generic channel-attribute diff this dialog emits. They are read from /shure-routing
// and written back through /shure/connect directly via the api boot. Mixing Station's per-list
// "Live names" scribble-strip sync is a separate switch, so the Shure name mode is independent.
const NEW_RECEIVER_VALUE = '__shure_new_receiver__';
const shureEnabled = computed(() => !!props.jobId && !!props.listId);
const shureLoading = ref(false);
const shureSaving = ref(false);
const receivers = ref([]);
// Job-wide slot occupancy + this list's bound channels, for the slot button row.
const boundChannels = ref([]);
const receiverSlots = ref([]);
const shure = ref(emptyShure());
const shureBaseline = ref(emptyShure());
// The last real receiver id, restored when the "New receiver…" action row is picked.
const lastReceiverId = ref('');
const newReceiverOpen = ref(false);
const newReceiverSaving = ref(false);
const newReceiver = ref(emptyNewReceiver());
// Two SEPARATE pickers (issue #198): a model preset fills model/channel count/flags, an RF
// band preset fills only the band. Both are extendable by typing a new value or with +.
const stockwirePick = ref(null);
const selectedModelId = ref(null);
const selectedBandId = ref(null);
const newPresetOpen = ref(false);
const newPresetSaving = ref(false);
const newPresetKind = ref('model');
const pendingPresetDone = ref(null);
const newPreset = ref(emptyNewPreset());
const modelOptions = computed(() => shurePresets.modelOptions);
const bandOptions = computed(() => shurePresets.bandOptions);

watch(selectedModelId, (id) => {
  const row = modelOptions.value.find((option) => option.id === id);
  if (row) newReceiver.value = applyShureModel(newReceiver.value, row);
});
watch(selectedBandId, (id) => {
  const row = bandOptions.value.find((option) => option.id === id);
  if (row) newReceiver.value = applyShureBand(newReceiver.value, row);
});

function emptyShure() {
  return { receiver_id: '', receiver_channel: 0, name_mode: 'inherit', static_label: '' };
}
function emptyNewReceiver() {
  return {
    name: '',
    model: '',
    ip: '',
    rf_band: '',
    channel_count: 2,
    dante: false,
    encryption: false,
    stockwire_product_id: null,
    stockwire_product_name: '',
  };
}
function emptyNewPreset() {
  return { kind: 'model', model: '', code: '', channel_count: 2, dante: false, encryption: false };
}

// A picked Stockwire product only carries id/name/sku/... on the wire, so fetch the product's
// free-form `specs` before prefilling. A typed (non-catalog) name has no id and is ignored here —
// the operator can still type the fields by hand, so the picker never blocks anything.
async function onStockwirePick(value) {
  stockwirePick.value = value;
  if (!value || !value.id) return;
  try {
    const product = await stockwireStore.getProduct(value.id);
    newReceiver.value = receiverFromStockwireProduct(product, newReceiver.value);
  } catch (err) {
    $q.notify({ type: 'warning', message: apiErrorText(err) });
  }
}

// q-select's @new-value: typing an unknown model OR band opens the preset form with it
// pre-filled. `done` is kept so the freshly created row can be selected once saved.
function onNewModel(value, done) {
  pendingPresetDone.value = done;
  newPreset.value = { ...emptyNewPreset(), kind: 'model', model: String(value || '').trim() };
  newPresetKind.value = 'model';
  newPresetOpen.value = true;
}
function onNewBand(value, done) {
  pendingPresetDone.value = done;
  newPreset.value = { ...emptyNewPreset(), kind: 'band', code: String(value || '').trim() };
  newPresetKind.value = 'band';
  newPresetOpen.value = true;
}
function openNewPreset(kind = 'model') {
  pendingPresetDone.value = null;
  newPreset.value = { ...emptyNewPreset(), kind };
  newPresetKind.value = kind;
  newPresetOpen.value = true;
}
function cancelNewPreset() {
  newPresetOpen.value = false;
  if (pendingPresetDone.value) {
    pendingPresetDone.value();
    pendingPresetDone.value = null;
  }
}
async function saveNewPreset() {
  const isBand = newPresetKind.value === 'band';
  const name = String(isBand ? newPreset.value.code : newPreset.value.model || '').trim();
  if (!name) {
    $q.notify({
      type: 'negative',
      message: t(isBand ? 'shure.bandRequired' : 'shure.presetModelRequired'),
    });
    return;
  }
  newPresetSaving.value = true;
  try {
    let created;
    if (isBand) {
      created = await shurePresets.addBand(name, props.jobId);
      newReceiver.value = applyShureBand(newReceiver.value, created);
    } else {
      created = await shurePresets.addModel(
        {
          model: name,
          channel_count: Number(newPreset.value.channel_count) || 2,
          dante: !!newPreset.value.dante,
          encryption: !!newPreset.value.encryption,
        },
        props.jobId,
      );
      newReceiver.value = applyShureModel(newReceiver.value, created);
    }
    newPresetOpen.value = false;
    if (pendingPresetDone.value) {
      pendingPresetDone.value(created.id, 'add-unique');
      pendingPresetDone.value = null;
    } else if (isBand) {
      selectedBandId.value = created.id;
    } else {
      selectedModelId.value = created.id;
    }
    // Applied directly above as well: a row duplicating a built-in is deduped out of the
    // options list, so the selection watch alone could not find it to prefill the form.
    $q.notify({ type: 'positive', message: t('shure.presetSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.presetAddFailed')) });
  } finally {
    newPresetSaving.value = false;
  }
}

// "New receiver…" is an action row, not a device id: keep it in the option list so both the select
// and the explicit Add button can open the inline dialog.
const receiverOptions = computed(() => [
  ...receivers.value.map((r) => ({
    value: r.device_id,
    label: r.model ? `${r.name} · ${r.model}` : r.name,
  })),
  { value: NEW_RECEIVER_VALUE, label: t('shure.newReceiver') },
]);
const nameModeOptions = computed(() => [
  { value: 'inherit', label: t('shure.nameModeInherit') },
  { value: 'disabled', label: t('shure.nameModeDisabled') },
  { value: 'static_patch', label: t('shure.nameModeStatic') },
  { value: 'dynamic_performer', label: t('shure.nameModeDynamic') },
]);
const selectedReceiver = computed(
  () => receivers.value.find((r) => r.device_id === shure.value.receiver_id) || null,
);
// One button per receiver slot. receiver_slots is job-wide (all lists); boundChannels is the
// list-scoped fallback for older APIs. A slot occupied by THIS channel is not "taken" for it.
function slotsFor(receiverId) {
  const count = Number(
    (receivers.value.find((r) => r.device_id === receiverId) || {}).channel_count,
  ) || 0;
  const occupied = new Map();
  const add = (row) => {
    const id = String(row.receiver_id || '');
    const slot = Number(row.channel) || 0;
    if (id === receiverId && slot > 0 && !occupied.has(slot)) occupied.set(slot, row);
  };
  receiverSlots.value.forEach(add);
  boundChannels.value.forEach(add);
  return Array.from({ length: count }, (_, i) => {
    const n = i + 1;
    const hit = occupied.get(n);
    const mine = hit && String(hit.channel_id) === String(props.channel?.id);
    return {
      n,
      taken: !!hit && !mine,
      label: hit
        ? String(hit.source_label || (hit.channel_number ? `Ch ${hit.channel_number}` : n))
        : '',
    };
  });
}
const slotOptions = computed(() => slotsFor(shure.value.receiver_id));
function firstFreeSlot(receiverId) {
  const slot = slotsFor(receiverId).find((s) => !s.taken);
  return slot ? slot.n : 0;
}
// Only a changed binding is sent, so an unrelated save never re-runs the backend backfill /
// shure.assignment push. Comparing against the baseline also avoids disconnecting a receiver when
// the optional routing lookup failed and the fields fell back to their defaults.
const shureDirty = computed(
  () =>
    shure.value.receiver_id !== shureBaseline.value.receiver_id ||
    Number(shure.value.receiver_channel) !== Number(shureBaseline.value.receiver_channel) ||
    shure.value.name_mode !== shureBaseline.value.name_mode ||
    shure.value.static_label !== shureBaseline.value.static_label,
);

async function loadShureRouting() {
  receivers.value = [];
  boundChannels.value = [];
  receiverSlots.value = [];
  shure.value = emptyShure();
  shureBaseline.value = emptyShure();
  lastReceiverId.value = '';
  if (!shureEnabled.value || !props.channel) return;
  shureLoading.value = true;
  try {
    const { data } = await api.get(
      `/jobs/${props.jobId}/graph/lists/${props.listId}/shure-routing`,
    );
    receivers.value = data.receivers || [];
    const normalise = (row, channelKey) => ({
      channel_id: String(row.channel_id),
      receiver_id: String(row.receiver_id || ''),
      channel: Number(row[channelKey]) || 0,
      source_label: String(row.source_label || ''),
      channel_number: Number(row.channel_number) || 0,
      static_label: String(row.static_label || ''),
    });
    boundChannels.value = (data.channels || []).map((c) => normalise(c, 'receiver_channel'));
    receiverSlots.value = (data.receiver_slots || []).map((s) => normalise(s, 'channel'));
    // channel_id is the graph device id; channel_number is a fallback for imported/legacy rows.
    const ch = props.channel;
    const row = (data.channels || []).find(
      (c) => c.channel_id === ch.id || c.channel_number === ch.attributes?.channel_number,
    );
    const initial = {
      receiver_id: row?.receiver_id || '',
      receiver_channel: row?.receiver_channel ?? 0,
      name_mode: row?.name_mode_inherited ? 'inherit' : (row?.name_mode || 'inherit'),
      static_label: row?.static_label || '',
    };
    // An unbound wireless channel defaults to the first free slot of a receiver, so the
    // operator never has to work out which channels are still available.
    if (initial.receiver_id && !initial.receiver_channel) {
      initial.receiver_channel = firstFreeSlot(initial.receiver_id);
    }
    shure.value = { ...initial };
    shureBaseline.value = { ...initial };
    lastReceiverId.value = initial.receiver_id;
  } catch {
    // Routing is optional (a venue rig, an older API, or a missing list). A failed lookup must
    // never break the existing channel editor: the Shure fields simply start empty (and, because
    // shureDirty is false, no connect is sent unless the operator actually edits them).
  } finally {
    shureLoading.value = false;
  }
}

function onReceiverSelect(value) {
  if (value === NEW_RECEIVER_VALUE) {
    shure.value.receiver_id = lastReceiverId.value;
    openNewReceiver();
  } else {
    lastReceiverId.value = value || '';
    // Picking a different receiver resets the slot to the first one still free on it.
    shure.value.receiver_channel = firstFreeSlot(value || '');
  }
}
function openNewReceiver() {
  newReceiver.value = emptyNewReceiver();
  selectedModelId.value = null;
  selectedBandId.value = null;
  stockwirePick.value = null;
  newReceiverOpen.value = true;
  // The catalog is global: re-fetch on open so a preset added in another job (which this
  // client's job room never hears about) shows up on the next open, like report templates.
  shurePresets.load().catch(() => {
    /* the built-in list always remains available; a failed fetch must not break the form */
  });
}

async function saveNewReceiver() {
  if (!shureEnabled.value) return;
  newReceiverSaving.value = true;
  try {
    const { data } = await api.post(
      `/jobs/${props.jobId}/graph/lists/${props.listId}/shure/receivers`,
      {
        name: String(newReceiver.value.name || '').trim(),
        model: String(newReceiver.value.model || '').trim(),
        ip: String(newReceiver.value.ip || '').trim(),
        rf_band: String(newReceiver.value.rf_band || '').trim(),
        channel_count: Number(newReceiver.value.channel_count) || 2,
        dante: !!newReceiver.value.dante,
        encryption: !!newReceiver.value.encryption,
        stockwire_product_id: newReceiver.value.stockwire_product_id || null,
        stockwire_product_name: newReceiver.value.stockwire_product_name || '',
      },
    );
    // The POST returns a GraphDeviceRead ({ id, ... }). Add it to the local options and select it
    // immediately so the operator can bind the channel without re-opening the dialog.
    const id = String(data.id);
    receivers.value = [
      ...receivers.value,
      {
        device_id: id,
        name: String(newReceiver.value.name || '').trim() || data.name || '',
        model: String(newReceiver.value.model || '').trim(),
        channel_count: Number(newReceiver.value.channel_count) || 2,
      },
    ];
    shure.value.receiver_id = id;
    lastReceiverId.value = id;
    // A fresh receiver starts on its first free (1-based) slot.
    shure.value.receiver_channel = firstFreeSlot(id);
    newReceiverOpen.value = false;
    $q.notify({ type: 'positive', message: t('shure.receiverAdded') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.addFailed')) });
  } finally {
    newReceiverSaving.value = false;
  }
}

// A receiver added straight from a LAN discovery result takes the same local path as one
// added through the form: offer it in the dropdown, select it and pre-fill the first free
// slot. The backend already published graph.device.upsert, so other workspaces are live (§11).
function onDiscoveredReceiverAdded(receiver) {
  receivers.value = [
    ...receivers.value.filter((r) => r.device_id !== receiver.device_id),
    receiver,
  ];
  shure.value.receiver_id = receiver.device_id;
  lastReceiverId.value = receiver.device_id;
  shure.value.receiver_channel = firstFreeSlot(receiver.device_id);
  newReceiverOpen.value = false;
  $q.notify({ type: 'positive', message: t('shure.receiverAdded') });
}

watch(
  () => props.modelValue,
  (open) => {
    if (open && props.channel) {
      Object.assign(form.value, channelForm());
      // Load the routing whenever the dialog opens, not only when the channel is already wireless:
      // the operator may switch the kind to Wireless in this same dialog, and the receiver options
      // must already be present. Skipped entirely for venue rigs / a missing job+list.
      if (shureEnabled.value) loadShureRouting();
    }
  },
  { immediate: true },
);

const sourceOfForm = computed(() =>
  form.value.stockwire_product_name
    ? { id: form.value.stockwire_product_id, name: form.value.stockwire_product_name }
    : null,
);
const standOfForm = computed(() =>
  form.value.stand_product_name
    ? { id: form.value.stand_product_id, name: form.value.stand_product_name }
    : null,
);

function onPickSource(pick) {
  form.value.stockwire_product_id = pick?.id ? String(pick.id) : null;
  form.value.stockwire_product_name = pick?.name || null;
  if (pick?.name && !form.value.source_label) form.value.source_label = pick.name;
}
function onPickStand(pick) {
  form.value.stand_product_id = pick?.id ? String(pick.id) : null;
  form.value.stand_product_name = pick?.name || null;
}

function swatchStyle(value) {
  if (!value) return {};
  const hex = colourToHex(value);
  return hex
    ? { background: hex, color: readableTextColour(hex) }
    : { background: '#9e9e9e', color: '#000' };
}

// The server mirrors the secondary leg's name/colour/group, so a secondary row cannot drive those
// here; the parent still renders the chip via the same helper it uses everywhere.
function stereoViewOf(channel) {
  const a = channel?.attributes || {};
  const linked = a.stereo_link_role === 'primary' || a.stereo_link_role === 'secondary';
  const isPrimary = a.stereo_link_role === 'primary';
  return { linked, isL: isPrimary };
}

// Normalise a form value the way the node stores it so an unchanged field is not needlessly written.
function norm(value, type) {
  if (type === 'number') {
    if (value === '' || value == null) return null;
    const n = Number(value);
    return Number.isNaN(n) ? null : n;
  }
  if (type === 'bool') return !!value;
  if (value === '' || value == null) return null;
  return value;
}

const ATTRIBUTE_KEYS = {
  input_type: 'string',
  stockwire_product_id: 'string',
  stockwire_product_name: 'string',
  stand_product_id: 'string',
  stand_product_name: 'string',
  source_label: 'string',
  instrument_group: 'string',
  performer_name: 'string',
  phantom_power: 'bool',
  color_code: 'string',
  wireless_pack: 'string',
  wireless_frequency_mhz: 'number',
  wireless_group: 'string',
  wireless_channel: 'string',
};

async function onSave() {
  const ch = props.channel;
  if (!ch) return;
  const changes = {};
  if (form.value.name !== ch.name) changes.name = form.value.name;

  const attributes = {};
  for (const [key, type] of Object.entries(ATTRIBUTE_KEYS)) {
    const next = norm(form.value[key], type);
    const current = norm(ch.attributes?.[key], type);
    if (next !== current) attributes[key] = next;
  }
  if (Object.keys(attributes).length) changes.attributes = attributes;

  const number = norm(form.value.channel_number, 'number');
  if (number !== norm(ch.attributes?.channel_number, 'number')) {
    changes.attributes = { ...(changes.attributes || {}), channel_number: number };
    changes.position = number;
  }

  const stereoChanged = form.value.stereo !== !!ch.attributes?.stereo;

  // Bind the receiver and CHAN_NAME policy through their own job-scoped endpoints. These are not
  // graph-store mutations, so they bypass the emitted diff and are applied directly with the api
  // boot. Only a changed wireless binding is POSTed (see shureDirty) so an unrelated save does not
  // re-run the backend backfill / shure.assignment push.
  //
  // Ordering matters: /shure/connect writes the SAME versioned graph row as the attribute diff.
  // Do it first and await it, then emit 'save'. Otherwise the two requests race and whichever
  // commit lands second raises StaleDataError. Emitting the diff afterwards is safe because the
  // graph store's versionedPatch three-way-merges the (now stale) expected_revision and retries;
  // the Shure keys are not in the diff, so there is no field conflict to show the operator.
  let shureDone = false;
  if (shureEnabled.value && form.value.input_type === 'wireless' && shureDirty.value) {
    shureSaving.value = true;
    try {
      await api.post(
        `/jobs/${props.jobId}/graph/lists/${props.listId}/shure/connect`,
        {
          channel_id: ch.id,
          receiver_id: shure.value.receiver_id || '',
          receiver_channel: Number(shure.value.receiver_channel) || 0,
          name_mode: shure.value.name_mode,
          static_label: shure.value.static_label || '',
        },
      );
      $q.notify({ type: 'positive', message: t('shure.saved') });
      shureDone = true;
    } catch (err) {
      $q.notify({ type: 'negative', message: apiErrorText(err, t('shure.connectFailed')) });
    } finally {
      shureSaving.value = false;
    }
  }

  if (Object.keys(changes).length) emit('save', changes);
  if (stereoChanged) emit('set-stereo', form.value.stereo);
  if (Object.keys(changes).length || stereoChanged || shureDone) emit('update:modelValue', false);
}
</script>

<style scoped>
.channel-edit-card {
  width: 720px;
  max-width: 100vw;
}
/* An unset swatch has no inline background, so give it a visible outline and a
   palette icon — otherwise the colour picker looks like an empty gap. */
.channel-edit-swatch {
  border: 1px solid rgba(255, 255, 255, 0.35);
}
.channel-edit-swatch.channel-swatch--unset {
  background: rgba(255, 255, 255, 0.08);
  color: var(--ec-text, #cfd8d3);
}
</style>
