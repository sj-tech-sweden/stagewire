<template>
  <!-- Move one or more channels to another number (issue #322). The server plans and applies the
       move (api/app/domains/audio/channel_move.py): the picked channels land as one block at the
       target in their own order, the channels in between shift, a stereo pair moves as one and
       stays on odd/even, and the console's built-in stereo inputs never move. The dialog asks for
       a dry run first and shows what will happen, including a gap a pair needs, before the move
       is applied. It is a dialog (not drag and drop) so it works the same by tap on a phone. -->
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <q-card
      :style="$q.screen.lt.sm ? '' : 'width: 520px; max-width: 92vw'"
      data-testid="move-channels-dialog"
    >
      <q-card-section class="text-h6">
        {{ t('workspace.moveChannelsTitle') }}
      </q-card-section>
      <q-card-section class="q-pt-none column q-gutter-sm">
        <q-select
          v-model="picked"
          dense
          outlined
          multiple
          use-chips
          use-input
          emit-value
          map-options
          input-debounce="0"
          :options="filtered"
          :label="t('workspace.moveWhich')"
          data-testid="move-channels-pick"
          @filter="filter"
        />
        <NumberField
          v-model="target"
          live
          nullable
          integer
          :min="1"
          :label="t('workspace.moveToChannel')"
          :hint="t('workspace.moveToChannelHint')"
          data-testid="move-channels-target"
        />
        <div
          v-if="error"
          class="text-negative text-body2"
          data-testid="move-channels-error"
        >
          {{ error }}
        </div>
        <template v-else-if="preview">
          <div
            class="text-body2"
            data-testid="move-channels-preview"
          >
            {{ previewText }}
          </div>
          <q-banner
            v-if="preview.gaps.length"
            dense
            rounded
            class="bg-warning text-dark"
            data-testid="move-channels-gap"
          >
            {{ t('workspace.moveGap', { pairs: preview.gaps.join(', ') }) }}
          </q-banner>
        </template>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          flat
          no-caps
          :label="t('common.cancel')"
          @click="emit('update:modelValue', false)"
        />
        <q-btn
          color="primary"
          no-caps
          :label="t('workspace.moveButton')"
          :loading="busy"
          :disable="!preview || !!error"
          data-testid="move-channels-apply"
          @click="apply"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { legacyId } from '@/utils/graphViews';
import NumberField from '@/components/NumberField.vue';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // the list's channel nodes (graph devices), in any order
  channels: { type: Array, default: () => [] },
  // `/jobs/<id>` or `/venues/<id>`: the same endpoint serves a venue's base rig
  root: { type: String, required: true },
  listId: { type: String, required: true },
});
const emit = defineEmits(['update:modelValue', 'moved']);
const { t } = useI18n();
const $q = useQuasar();

const picked = ref([]);
const target = ref(null);
const preview = ref(null);
const error = ref('');
const busy = ref(false);
const query = ref('');

const numberOf = (node) => Number(node.attributes?.channel_number) || 0;
const options = computed(() =>
  [...props.channels]
    .sort((a, b) => numberOf(a) - numberOf(b))
    .map((node) => ({ value: legacyId(node), label: `${numberOf(node) || '–'} ${node.name}`.trim() })),
);
const filtered = computed(() => {
  const q = query.value.toLowerCase();
  return q ? options.value.filter((o) => o.label.toLowerCase().includes(q)) : options.value;
});
function filter(value, update) {
  update(() => {
    query.value = value || '';
  });
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    picked.value = [];
    target.value = null;
    preview.value = null;
    error.value = '';
  },
);

const body = () => ({ channel_ids: picked.value, to: Number(target.value) });
const url = computed(() => `${props.root}/channel-lists/${props.listId}/channels/move`);

// Ask the server what the move would do whenever the choice changes. A newer answer always wins:
// `asked` numbers the requests so a slow reply to an older choice is ignored.
let asked = 0;
watch([picked, target], async () => {
  preview.value = null;
  error.value = '';
  if (!picked.value.length || !(Number(target.value) >= 1)) return;
  const mine = ++asked;
  try {
    const { data } = await api.post(url.value, { ...body(), dry_run: true });
    if (mine === asked) preview.value = data;
  } catch (err) {
    if (mine === asked) error.value = apiErrorText(err);
  }
});

const byId = computed(() => new Map(props.channels.map((n) => [legacyId(n), n])));
// "Kick, Snare → Ch 20–21 · 12 other channels shift"
const previewText = computed(() => {
  if (!preview.value) return '';
  const moved = picked.value.map((id) => byId.value.get(id)).filter(Boolean);
  const numbers = moved.map((n) => preview.value.numbers[legacyId(n)] ?? numberOf(n));
  const low = Math.min(...numbers);
  const high = Math.max(...numbers);
  // `moved` is the whole block (a picked stereo leg brings its partner); the rest only shift
  const block = new Set(preview.value.moved || picked.value);
  const others = Object.keys(preview.value.numbers).filter((id) => !block.has(id)).length;
  return t('workspace.movePreview', {
    names: moved.map((n) => n.name).join(', '),
    range: low === high ? `${low}` : `${low}–${high}`,
    others,
  });
});

async function apply() {
  busy.value = true;
  try {
    await api.post(url.value, body());
    $q.notify({ type: 'positive', message: t('workspace.moveDone') });
    emit('moved');
    emit('update:modelValue', false);
  } catch (err) {
    error.value = apiErrorText(err);
  } finally {
    busy.value = false;
  }
}
</script>
