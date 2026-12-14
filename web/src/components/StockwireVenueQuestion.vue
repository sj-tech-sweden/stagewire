<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      style="width: 520px; max-width: 100vw"
      data-testid="venue-question"
    >
      <q-card-section class="text-h6">
        {{ t('stockwire.venueQuestionTitle') }}
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div class="q-mb-sm">
          {{ toStockwire
            ? t('stockwire.venueToStockwire', { name: question?.name })
            : t('stockwire.venueFromStockwire', { name: question?.name }) }}
        </div>
        <q-option-group
          v-model="choice"
          :options="choices"
          type="radio"
          data-testid="venue-question-choice"
        />
        <q-select
          v-if="choice === 'other' && toStockwire"
          v-model="picked"
          class="q-mt-sm"
          dense
          outlined
          use-input
          emit-value
          map-options
          input-debounce="300"
          :options="rentalOptions"
          :label="t('stockwire.pickStockwireVenue')"
          data-testid="venue-question-pick"
          @filter="filterRental"
        />
        <q-select
          v-else-if="choice === 'other'"
          v-model="picked"
          class="q-mt-sm"
          dense
          outlined
          emit-value
          map-options
          :options="stagewireOptions"
          :label="t('stockwire.pickAnother')"
          data-testid="venue-question-pick"
        />
        <div
          v-if="message"
          class="text-caption text-negative q-mt-sm"
        >
          {{ message }}
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('common.cancel')"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :disable="!ready"
          :label="t('workspace.save')"
          data-testid="venue-question-save"
          :action="submit"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
// The "which venue is this?" question of #293, asked once per venue and then remembered on the
// Stagewire venue (Venue.stockwire_venue_id), so the next job at that venue does not ask.
//
// Two directions, one dialog:
// - toStockwire: a Stagewire venue is about to go to stockwire-rental (creating or linking a
//   job). The options are rental venues with the same name, creating it in rental, or searching.
//   question = { direction: 'toStockwire', venueId, name, options: [{ id, name }] }
// - fromStockwire: a linked rental job has a venue no Stagewire venue is linked to (link,
//   deeplink, refresh on open). The options are Stagewire venues with the same name, creating
//   one, or any other Stagewire venue. The job then gets the venue (and its base rig).
//   question = { direction: 'fromStockwire', jobId, name, options: [{ id, name }] }
//
// Emits `answered` with the API result once the link is saved; cancelling saves nothing.
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import AsyncBtn from '@/components/AsyncBtn.vue';
import { apiErrorText } from '@/utils/errors';
import { useStockwireStore } from '@/stores/stockwire';
import { useVenuesStore } from '@/stores/venues';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  question: { type: Object, default: null },
});
const emit = defineEmits(['update:modelValue', 'answered']);
const { t } = useI18n();
const stockwire = useStockwireStore();
const venues = useVenuesStore();

const choice = ref('');
const picked = ref(null);
const rentalOptions = ref([]);
const message = ref('');

const toStockwire = computed(() => props.question?.direction === 'toStockwire');
const choices = computed(() => {
  const name = props.question?.name || '';
  const matches = (props.question?.options || []).map((o) => ({
    value: `match:${o.id}`,
    label: toStockwire.value
      ? t('stockwire.useStockwireVenue', { name: o.name })
      : t('stockwire.useStagewireVenue', { name: o.name }),
  }));
  return [
    ...matches,
    {
      value: 'create',
      label: toStockwire.value
        ? t('stockwire.createStockwireVenue', { name })
        : t('stockwire.createStagewireVenue', { name }),
    },
    { value: 'other', label: t('stockwire.pickAnother') },
  ];
});
const stagewireOptions = computed(() =>
  venues.venues.map((v) => ({ value: v.id, label: v.name })),
);
const ready = computed(() => choice.value && (choice.value !== 'other' || picked.value));

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    // Preselect the single same-name suggestion: the common case is one click.
    choice.value = choices.value[0]?.value || '';
    picked.value = null;
    message.value = '';
    if (!toStockwire.value) venues.fetchVenues();
  },
);

async function filterRental(text, update) {
  let rows = [];
  try {
    rows = await stockwire.searchRentalVenues(text);
  } catch {
    rows = [];
  }
  update(() => {
    rentalOptions.value = rows.map((v) => ({
      value: v.id,
      label: v.city ? `${v.name} · ${v.city}` : v.name,
    }));
  });
}

async function submit() {
  message.value = '';
  const id = choice.value.startsWith('match:') ? choice.value.slice(6) : picked.value;
  const create = choice.value === 'create';
  try {
    const result = toStockwire.value
      ? await stockwire.linkVenue(
        props.question.venueId,
        create ? { create: true } : { stockwire_venue_id: String(id) },
      )
      : await stockwire.answerJobVenue(
        props.question.jobId,
        create ? { create: true } : { venue_id: id },
      );
    emit('answered', result);
    emit('update:modelValue', false);
  } catch (err) {
    message.value = apiErrorText(err) || t('stockwire.noIntegration');
  }
}
</script>
