<template>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ t("console.dcaHelp") }}
  </div>
  <div class="row q-col-gutter-sm">
    <div
      v-for="n in dcaNumbers"
      :key="n"
      class="col-12 col-md-6"
    >
      <q-card
        v-if="dcaDraft[n]"
        flat
        bordered
        class="q-pa-sm"
        data-testid="console-dca"
      >
        <div class="row items-center q-gutter-sm no-wrap q-mb-sm">
          <q-badge
            color="amber-9"
            text-color="black"
          >
            DCA {{ n }}
          </q-badge>
          <q-btn
            dense
            flat
            no-caps
            class="channel-swatch"
            :class="{ 'channel-swatch--unset': !dcaDraft[n].color }"
            :style="busSwatchStyle(dcaDraft[n].color)"
            :aria-label="t('workspace.colourPick')"
            data-testid="dca-colour"
          >
            <q-popup-proxy @hide="commitDcaColour(n)">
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
                    class="tap-target-dot"
                    :style="{ background: preset }"
                    :aria-label="preset"
                    @click="setDcaColour(n, preset)"
                  />
                </div>
                <q-color
                  :model-value="dcaColourDraft(n)"
                  format-model="hex"
                  no-header
                  no-footer
                  default-view="spectrum"
                  flat
                  @update:model-value="(v) => (pendingDcaColour = { n, value: v })"
                  @change="(v) => setDcaColour(n, v)"
                />
                <q-btn
                  v-close-popup
                  flat
                  dense
                  no-caps
                  icon="format_color_reset"
                  data-edit
                  :label="t('workspace.colourClear')"
                  :disable="!dcaDraft[n].color"
                  @click="setDcaColour(n, null)"
                />
              </q-card>
            </q-popup-proxy>
          </q-btn>
          <q-input
            v-model="dcaDraft[n].name"
            dense
            outlined
            class="col"
            :label="t('console.dcaName')"
            data-testid="console-dca-name"
            @update:model-value="dcaSaver.schedule()"
          />
        </div>
        <!-- DCA notes: rendered as markdown (the common NotesDisplay); editing opens the shared
             markdown editor, matching the bus notes pattern. -->
        <div class="row items-start q-gutter-xs q-mb-sm">
          <NotesDisplay
            v-if="dcaDraft[n].notes"
            class="col"
            :notes="dcaDraft[n].notes"
            :rows="3"
          />
          <q-btn
            dense
            flat
            no-caps
            size="sm"
            :icon="dcaDraft[n].notes ? 'edit' : 'add'"
            :label="dcaDraft[n].notes ? undefined : t('console.dcaNotes')"
            :aria-label="t('app.actions.edit')"
            data-testid="console-dca-edit-notes"
            @click="openDcaNotes(n)"
          />
        </div>
        <StripPicker
          v-model="dcaDraft[n].members"
          :items="dcaItems"
          :label="t('console.dcaMembers')"
          :title="t('console.dcaPickTitle', { n })"
          data-testid="console-dca-members"
          @update:model-value="dcaSaver.flush()"
        />
        <div class="text-caption text-grey-6 q-mt-xs">
          {{ t("console.dcaCount", { n: dcaDraft[n].members.length }) }}
        </div>
      </q-card>
    </div>
  </div>
</template>

<script setup>
// The "dca" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import NotesDisplay from '@/components/NotesDisplay.vue';
import StripPicker from '@/components/StripPicker.vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  PRESET_COLOURS,
  busSwatchStyle,
  commitDcaColour,
  dcaColourDraft,
  dcaDraft,
  dcaItems,
  dcaNumbers,
  dcaSaver,
  openDcaNotes,
  pendingDcaColour,
  setDcaColour,
  t,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* copied from ConsolePanel.vue: the panel's scoped styles do not reach a child */
.channel-swatch {
  width: 28px;
  height: 28px;
  min-height: 28px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid rgba(128, 128, 128, 0.6);
}
.channel-swatch--unset {
  border-style: dashed;
}
</style>
