<template>
  <!-- A simple look for the 3D view: per kind of fixture a colour, a level, and for moving heads a
       position and gobo, with an effect. Only the view changes: nothing is sent to the rig. Looks
       are saved on the job, so the crew sees them; editors save and delete. -->
  <div
    class="q-pa-sm look-panel"
    data-testid="look-panel"
  >
    <div class="row items-center no-wrap q-mb-xs">
      <div class="text-subtitle2 col">
        {{ t('looks.title') }}
      </div>
      <q-btn
        flat
        dense
        round
        icon="close"
        :aria-label="t('app.actions.close')"
        data-view-ok
        data-testid="look-close"
        @click="emit('close')"
      />
    </div>
    <div class="text-caption text-grey-6 q-mb-xs">
      {{ t('looks.hint') }}
    </div>
    <div class="row q-gutter-xs q-mb-sm">
      <q-chip
        v-for="l in BUILTIN_LOOKS"
        :key="l.id"
        clickable
        dense
        :outline="modelValue?.id !== l.id"
        color="warning"
        text-color="white"
        data-view-ok
        :data-testid="`look-builtin-${l.id}`"
        @click="pick(l, t(`looks.builtin.${l.id}`))"
      >
        {{ t(`looks.builtin.${l.id}`) }}
      </q-chip>
      <q-chip
        v-for="l in saved"
        :key="l.id"
        clickable
        dense
        :removable="canEdit"
        :outline="modelValue?.id !== l.id"
        color="info"
        text-color="white"
        data-view-ok
        data-testid="look-saved"
        @click="pick(l, l.name)"
        @remove="emit('delete', l.id)"
      >
        {{ l.name }}
      </q-chip>
    </div>

    <div
      v-if="!kinds.length"
      class="text-caption text-grey-6"
    >
      {{ t('looks.noFixtures') }}
    </div>
    <div
      v-for="kind in kinds"
      :key="kind"
      class="q-mb-sm"
      data-testid="look-group"
      :data-kind="kind"
      :data-position="group(kind)?.position || ''"
    >
      <div class="row items-center no-wrap">
        <q-toggle
          :model-value="!!group(kind)"
          dense
          :label="t(`looks.kind.${kind}`)"
          data-view-ok
          :data-testid="`look-on-${kind}`"
          @update:model-value="(v) => setGroup(kind, v ? newGroupLook() : null)"
        />
      </div>
      <template v-if="group(kind)">
        <div class="row q-gutter-xs q-mt-xs">
          <button
            v-for="c in LOOK_PALETTE"
            :key="c"
            type="button"
            class="swatch"
            :class="{ 'swatch--on': group(kind).colour === c && group(kind).effect !== 'rainbow' }"
            :style="{ background: c }"
            :aria-label="c"
            data-view-ok
            :data-testid="`look-colour-${kind}`"
            @click="change(kind, { colour: c, effect: group(kind).effect === 'rainbow' ? 'none' : group(kind).effect })"
          />
        </div>
        <!-- white at a colour temperature: tungsten to daylight -->
        <div class="row q-gutter-xs q-mt-xs items-center">
          <span class="text-caption text-grey-6">{{ t('looks.white') }}</span>
          <q-chip
            v-for="w in LOOK_WHITES"
            :key="w.kelvin"
            dense
            clickable
            size="sm"
            :outline="group(kind).colour !== w.colour"
            :style="{ background: group(kind).colour === w.colour ? w.colour : undefined, color: group(kind).colour === w.colour ? '#222' : undefined }"
            data-view-ok
            :data-testid="`look-white-${kind}`"
            @click="change(kind, { colour: w.colour, effect: group(kind).effect === 'rainbow' ? 'none' : group(kind).effect })"
          >
            {{ w.kelvin }} K
          </q-chip>
        </div>
        <div class="row items-center no-wrap q-mt-xs">
          <span class="text-caption text-grey-6 q-mr-sm">{{ t('looks.level') }}</span>
          <q-slider
            :model-value="group(kind).level"
            :min="0"
            :max="1"
            :step="0.05"
            dense
            color="amber"
            data-view-ok
            :data-testid="`look-level-${kind}`"
            @update:model-value="(v) => change(kind, { level: v })"
          />
        </div>
        <div class="row q-gutter-xs items-center">
          <q-select
            :model-value="group(kind).effect"
            :options="effectOptions(kind)"
            emit-value
            map-options
            dense
            options-dense
            outlined
            class="col"
            :label="t('looks.effect')"
            data-view-ok
            :data-testid="`look-effect-${kind}`"
            @update:model-value="(v) => change(kind, { effect: v })"
          />
          <q-select
            v-if="kind === 'moving_head'"
            :model-value="group(kind).position"
            :options="positionOptions"
            emit-value
            map-options
            dense
            options-dense
            outlined
            class="col"
            :label="t('looks.positionLabel')"
            data-view-ok
            data-testid="look-position"
            @update:model-value="(v) => change(kind, { position: v })"
          />
        </div>
        <q-btn
          v-if="kind === 'moving_head'"
          :color="picking ? 'amber-8' : 'primary'"
          :outline="!picking"
          dense
          no-caps
          icon="ads_click"
          class="full-width q-mt-xs"
          :label="t(picking ? 'aimAt.picking' : 'looks.aimHeads')"
          data-view-ok
          data-testid="look-aim-heads"
          @click="emit('pick-heads')"
        />
        <div class="row q-gutter-sm items-center q-mt-xs">
          <q-toggle
            :model-value="group(kind).strobe"
            dense
            :label="t('looks.strobe')"
            data-view-ok
            :data-testid="`look-strobe-${kind}`"
            @update:model-value="(v) => change(kind, { strobe: v })"
          />
          <q-select
            v-if="kind === 'moving_head'"
            :model-value="group(kind).gobo"
            :options="[0, 1, 2, 3, 4, 5, 6].map((g) => ({ value: g, label: g ? t('looks.goboN', { n: g }) : t('looks.goboOpen') }))"
            emit-value
            map-options
            dense
            options-dense
            outlined
            style="min-width: 110px"
            :label="t('looks.gobo')"
            data-view-ok
            data-testid="look-gobo"
            @update:model-value="(v) => change(kind, { gobo: v })"
          />
        </div>
      </template>
    </div>

    <div class="row q-gutter-xs items-center q-mt-sm">
      <q-input
        v-model="name"
        dense
        outlined
        class="col"
        :label="t('looks.name')"
        data-edit
        data-testid="look-name"
        @keyup.enter="save"
      />
      <q-btn
        dense
        no-caps
        color="primary"
        icon="bookmark_add"
        :label="t('looks.save')"
        :disable="!name.trim() || !modelValue || !canEdit"
        data-edit
        data-testid="look-save"
        @click="save"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import {
  BUILTIN_LOOKS,
  LOOK_EFFECTS,
  LOOK_PALETTE,
  LOOK_POSITIONS,
  LOOK_WHITES,
  copyLook,
  newGroupLook,
} from '@/utils/simpleLooks';

const props = defineProps({
  // the look shown now: { id, name, groups }
  modelValue: { type: Object, default: null },
  // the kinds of fixture in the rig (par, moving_head, bar, strobe), so only those are offered
  kinds: { type: Array, default: () => [] },
  saved: { type: Array, default: () => [] },
  // viewers try looks but can't save or delete them
  canEdit: { type: Boolean, default: false },
  // waiting for the tap on where the heads should point
  picking: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue', 'save', 'delete', 'close', 'pick-heads']);
const { t } = useI18n();
const name = ref('');

// "at a spot" is set by tapping the spot (Aim heads at a spot), so it is only listed once set
const positionOptions = computed(() =>
  [...LOOK_POSITIONS, ...(group('moving_head')?.position === 'point' ? ['point'] : [])].map((p) => ({
    value: p,
    label: t(`looks.position.${p}`),
  })),
);
const group = (kind) => props.modelValue?.groups?.[kind] || null;
// a sweep turns heads, so it is only offered for them
const effectOptions = (kind) =>
  LOOK_EFFECTS.filter((e) => e !== 'sweep' || kind === 'moving_head').map((e) => ({ value: e, label: t(`looks.effects.${e}`) }));

function pick(look, label) {
  emit('update:modelValue', { ...copyLook(look), name: label });
}
// an edit makes the look a new, unsaved one (it no longer is the chip it started from)
function setGroup(kind, value) {
  const look = copyLook(props.modelValue || { groups: {} });
  look.groups[kind] = value;
  emit('update:modelValue', { ...look, id: 'custom', name: t('looks.custom') });
}
const change = (kind, changes) => setGroup(kind, { ...group(kind), ...changes });

function save() {
  const label = name.value.trim();
  if (!label || !props.modelValue) return;
  emit('save', label);
  name.value = '';
}
</script>

<style scoped>
.look-panel {
  min-width: 260px;
}
.swatch {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 2px solid rgba(128, 128, 128, 0.45);
  cursor: pointer;
  padding: 0;
}
.swatch--on {
  border-color: #fff;
  box-shadow: 0 0 0 2px #ffb300;
}
</style>
