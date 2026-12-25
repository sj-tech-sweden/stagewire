<template>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ t("console.fxHelp") }}
  </div>
  <div class="row items-center q-gutter-sm q-mb-sm">
    <div data-testid="console-fx-count">
      {{ fxConfigured }}{{ summary?.fx_capacity ? ` / ${summary.fx_capacity}` : "" }}
      {{ t("console.fxSetUp") }}
    </div>
    <q-btn
      v-if="!fxBuiltIn"
      outline
      color="primary"
      no-caps
      dense
      icon="add"
      data-edit
      :label="t('console.fxAdd')"
      data-testid="console-fx-add"
      @click="addFx"
    />
    <span
      v-else
      class="text-caption text-grey-6"
    >{{ t("console.fxBuiltInNote", { n: summary.fx_capacity }) }}</span>
  </div>
  <div
    v-if="!fxDraft.length"
    class="text-grey-6"
  >
    {{ t("console.fxNone") }}
  </div>
  <q-card
    v-for="(engine, i) in fxDraft"
    :key="engine.id"
    flat
    bordered
    class="q-pa-sm q-mb-sm"
    :class="{ 'fx-placeholder': !fxIsConfigured(engine) }"
    data-testid="console-fx"
  >
    <div class="row q-col-gutter-sm items-center">
      <div class="col-12 col-sm-4">
        <q-input
          v-model="engine.name"
          dense
          outlined
          :label="t('console.fxName')"
          data-testid="console-fx-name"
          @update:model-value="fxSaver.schedule()"
        />
      </div>
      <div class="col-6 col-sm-3">
        <q-select
          v-model="engine.type"
          :options="fxTypes"
          emit-value
          map-options
          dense
          outlined
          :label="t('console.fxType')"
          data-testid="console-fx-type"
          @update:model-value="fxSaver.flush()"
        />
      </div>
      <div class="col-6 col-sm-3">
        <q-toggle
          v-model="engine.stereo_return"
          :label="t('console.fxStereoReturn')"
          data-testid="console-fx-stereo"
          @update:model-value="fxSaver.flush()"
        />
      </div>
      <div
        v-if="summary?.budget?.enabled"
        class="col-6 col-sm-2"
      >
        <q-toggle
          :model-value="engine.send_mode === 'stereo'"
          :label="t('console.fxSendStereo')"
          data-testid="console-fx-send-stereo"
          @update:model-value="(v) => { engine.send_mode = v ? 'stereo' : 'mono'; fxSaver.flush(); }"
        />
      </div>
      <div class="col-12 col-sm-2 text-right">
        <q-chip
          v-if="!fxIsConfigured(engine)"
          dense
          square
          outline
          data-testid="console-fx-placeholder"
        >
          {{ t("console.fxBuiltInChip") }}
        </q-chip>
        <q-toggle
          v-if="fader?.enabled"
          :model-value="fxOnFaders(engine)"
          dense
          :label="t('console.fxOnFaders')"
          :data-testid="`console-fx-on-faders`"
          @update:model-value="(v) => setFxOnFaders(engine, v)"
        />
        <q-btn
          v-if="fxBuiltIn"
          flat
          dense
          no-caps
          icon="restart_alt"
          :label="t('console.fxReset')"
          :disable="!fxIsConfigured(engine)"
          data-testid="console-fx-reset"
          @click="resetFx(i)"
        />
        <q-btn
          v-else
          flat
          round
          dense
          color="negative"
          icon="delete"
          data-edit
          :aria-label="t('workspace.remove')"
          class="ec-tap"
          data-testid="console-fx-remove"
          @click="removeFx(i)"
        />
      </div>
    </div>
    <StripPicker
      v-model="engine.sends"
      :items="sendItems"
      class="q-mt-sm"
      :label="t('console.fxSends')"
      :title="t('console.fxPickTitle', { name: engine.name })"
      data-testid="console-fx-sends"
      @update:model-value="fxSaver.flush()"
    />
    <div class="text-caption text-grey-6 q-mt-xs">
      {{ t("console.fxSendCount", { n: engine.sends.length }) }}
    </div>
  </q-card>
</template>

<script setup>
// The "fx" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import StripPicker from '@/components/StripPicker.vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  addFx,
  fader,
  fxBuiltIn,
  fxConfigured,
  fxDraft,
  fxIsConfigured,
  fxOnFaders,
  fxSaver,
  fxTypes,
  removeFx,
  resetFx,
  sendItems,
  setFxOnFaders,
  summary,
  t,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* copied from ConsolePanel.vue: the panel's scoped styles do not reach a child */
.fx-placeholder { opacity: 0.65; }
</style>
