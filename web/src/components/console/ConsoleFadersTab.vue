<template>
  <div
    v-if="!fader?.enabled"
    class="text-grey-6"
    data-testid="console-no-faders"
  >
    {{ t("console.noSurface") }}
  </div>
  <template v-else>
    <div class="text-caption text-grey-6 q-mb-sm">
      {{ t("console.faderNote") }} {{ t("console.faderAutoFill") }}
    </div>
    <div class="row items-center q-gutter-sm q-mb-sm">
      <!-- starting point (follows the console) until the first edit; then it is the engineer's -->
      <q-chip
        dense
        :color="fader.custom ? 'primary' : undefined"
        :text-color="fader.custom ? 'white' : undefined"
        :outline="!fader.custom"
        :icon="fader.custom ? 'push_pin' : 'auto_awesome'"
        :data-testid="fader.custom ? 'console-fader-custom' : 'console-fader-start'"
      >
        {{ fader.custom ? t("console.faderCustom") : t("console.faderStart") }}
      </q-chip>
      <q-chip
        v-if="unplacedCount > 0"
        dense
        clickable
        color="warning"
        text-color="black"
        icon="inventory_2"
        data-testid="console-fader-unplaced"
        @click="showUnplaced"
      >
        {{ t("console.faderUnplacedN", { n: unplacedCount }) }}
      </q-chip>
      <!-- edits save the moment they are made; this only turns dragging / choosing on -->
      <q-btn
        :outline="!editingFaders"
        :color="editingFaders ? 'primary' : undefined"
        no-caps
        dense
        :icon="editingFaders ? 'check' : 'edit'"
        :label="editingFaders ? t('console.faderDone') : t('console.faderEdit')"
        data-testid="console-fader-edit"
        @click="editingFaders ? (editingFaders = false) : startFaderEdit()"
      />
      <span
        v-if="editingFaders"
        class="text-caption text-grey-6"
      >{{ t("console.faderAutosaveNote") }}</span>
      <q-btn
        flat
        no-caps
        dense
        icon="auto_fix_high"
        data-edit
        :label="t('console.faderAutoFillBtn')"
        data-testid="console-fader-autofill"
        @click="autoFillFaders"
      />
      <q-btn
        flat
        no-caps
        dense
        icon="playlist_add"
        data-edit
        :disable="!(unplacedCount > 0)"
        :label="t('console.faderPlaceUnplaced', { n: unplacedCount })"
        data-testid="console-fader-place-unplaced"
        @click="placeUnplaced"
      />
    </div>
    <EcBanner
      v-if="fader.overflow"
      tone="warning"
      class="q-mb-sm"
    >
      {{ t("console.faderOverflow", { n: fader.overflow }) }}
    </EcBanner>
    <!-- built-in FX nobody has set up are not on the faders by default; add them here -->
    <div
      v-if="hiddenFx.length"
      class="q-mb-sm q-pa-sm hidden-fx"
      data-testid="console-hidden-fx"
    >
      <div class="row items-center q-gutter-sm q-mb-xs">
        <q-icon
          name="visibility_off"
          size="18px"
        />
        <span class="text-subtitle2">{{ t("console.hiddenFx") }} ({{ hiddenFx.length }})</span>
        <q-space />
        <q-btn
          dense
          outline
          color="primary"
          no-caps
          icon="playlist_add"
          data-edit
          :label="t('console.addAllFx')"
          data-testid="console-add-all-fx"
          @click="addToFaders(hiddenFx.map((x) => x.id))"
        />
      </div>
      <div class="row q-gutter-xs">
        <q-chip
          v-for="st in hiddenFx"
          :key="st.id"
          dense
          square
          clickable
          :class="`kind-${st.kind}`"
          :icon="stripKindIcon(st.kind)"
          :aria-label="`${st.label} — ${t('console.addToFaders')}`"
          :data-testid="`console-hidden-fx-strip`"
          @click="addToFaders([st.id])"
        >
          {{ st.label }}
          <span
            v-if="$q.screen.lt.sm"
            class="q-ml-xs text-caption"
          >{{ t("console.addToFaders") }}</span>
          <q-tooltip v-if="!$q.screen.lt.sm">
            {{ t("console.addToFaders") }}
          </q-tooltip>
          <q-icon
            name="add"
            size="14px"
            class="q-ml-xs"
          />
        </q-chip>
      </div>
    </div>
    <q-tabs
      v-model="layerNo"
      dense
      align="left"
      active-color="primary"
      indicator-color="primary"
      no-caps
      mobile-arrows
    >
      <q-tab
        v-for="l in fader.layers"
        :key="l.layer"
        :name="l.layer"
        :label="t('console.layer', { n: l.layer })"
      />
    </q-tabs>
    <div
      class="row q-col-gutter-md q-mt-xs"
      data-testid="console-fader-grid"
    >
      <div
        v-for="bank in currentLayer?.banks || []"
        :key="bank.id"
        class="col-12 col-md"
      >
        <div class="text-subtitle2 q-mb-xs">
          {{ bank.label || bank.id }}
        </div>
        <div class="fader-bank">
          <div
            v-for="s in bank.strips"
            :key="s.fader"
            class="fader-strip"
            :class="[
              `kind-${s.kind}`,
              {
                'fader-editable': editingFaders,
                'fader-over': overSlot === s.slot,
                'console-lit': s.kind === 'input' && !!s.id && litChannels.has(s.id),
              },
            ]"
            :draggable="editingFaders && !!s.id"
            data-testid="console-fader"
            @click="onCellTap(s)"
            @dragstart="editingFaders && onDragStart($event, { slot: s.slot })"
            @dragend="onDragEnd"
            @dragover.prevent="editingFaders && (overSlot = s.slot)"
            @dragleave="overSlot === s.slot && (overSlot = null)"
            @drop.prevent="editingFaders && onDropCell(s.slot, $event)"
          >
            <div class="text-caption text-grey-5 row items-center no-wrap">
              {{ s.fader }}
              <q-icon
                v-if="s.kind !== 'empty'"
                :name="stripKindIcon(s.kind)"
                size="12px"
                class="q-ml-xs"
              />
              <q-icon
                v-if="draftPinned(s)"
                name="push_pin"
                size="12px"
                class="q-ml-xs"
                data-testid="console-fader-pin"
              />
              <q-badge
                v-if="s.id && placementCount(s) > 1"
                color="primary"
                class="q-ml-xs"
                data-testid="console-fader-dup"
              >
                ×{{ placementCount(s) }}
              </q-badge>
            </div>
            <div class="ellipsis text-weight-medium">
              {{ s.label || "—" }}
            </div>
            <div class="text-caption">
              {{ s.kind === "empty" ? "" : s.number }}<span v-if="s.stereo"> · ST</span>
              <span v-if="s.kind === 'dca' && s.members"> · {{ s.members }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Strip tray: drag a strip onto a fader to pin it there, drop a strip here to unpin it.
         Tapping a fader still opens the chooser, which is the touch / keyboard path. -->
    <div
      v-if="editingFaders"
      class="fader-tray q-mt-md"
      :class="{ 'fader-over': overTray }"
      data-testid="console-fader-tray"
      @dragover.prevent="overTray = true"
      @dragleave="overTray = false"
      @drop.prevent="onDropTray"
    >
      <div class="text-caption text-grey-6 q-mb-xs">
        {{ t("console.faderTray") }}
      </div>
      <div
        v-if="$q.screen.lt.sm"
        class="text-caption text-primary q-mb-xs"
        data-testid="console-fader-tray-tap-hint"
      >
        {{ pendingStrip ? t("console.faderTrayTapPending") : t("console.faderTrayTap") }}
      </div>
      <div class="row items-center q-gutter-xs q-mb-xs">
        <q-chip
          dense
          clickable
          :outline="!trayUnplacedOnly"
          color="warning"
          text-color="black"
          icon="inventory_2"
          data-testid="console-fader-tray-unplaced"
          @click="trayUnplacedOnly = !trayUnplacedOnly"
        >
          {{ t("console.faderTrayUnplaced") }}
        </q-chip>
        <q-input
          v-model="trayQuery"
          data-view-ok
          dense
          outlined
          clearable
          class="col"
          :label="t('common.search')"
          data-testid="console-fader-tray-search"
        />
        <q-chip
          v-for="k in trayKinds"
          :key="k.kind"
          dense
          clickable
          :outline="!trayKindsOn.includes(k.kind)"
          color="primary"
          text-color="white"
          :icon="stripKindIcon(k.kind)"
          :data-testid="`console-fader-tray-kind-${k.kind}`"
          @click="toggleTrayKind(k.kind)"
        >
          {{ t(`console.stripKind.${k.kind}`) }} {{ k.n }}
        </q-chip>
      </div>
      <div class="row q-gutter-xs">
        <q-chip
          v-for="st in trayStrips"
          :key="st.id"
          dense
          square
          clickable
          draggable="true"
          :class="[
            `kind-${st.kind}`,
            { 'fader-tray-chip--armed': pendingStrip === st.id },
          ]"
          :icon="stripKindIcon(st.kind)"
          :outline="stripState(st.id) === 'unplaced'"
          :color="stripState(st.id) === 'unplaced' ? 'warning' : undefined"
          data-testid="console-fader-tray-strip"
          @click="onTrayStripTap(st)"
          @dragstart="onDragStart($event, { strip: st.id })"
          @dragend="onDragEnd"
        >
          {{ st.number }} {{ st.label }}
          <EcStatusChip
            v-if="trayPlacements(st.id) > 0"
            class="q-ml-xs"
            data-testid="console-fader-tray-placed"
          >
            {{ t("console.placedN", { n: trayPlacements(st.id) }) }}
          </EcStatusChip>
          <!-- tap equivalent of dropping a placed strip back on the tray -->
          <q-btn
            v-if="$q.screen.lt.sm && trayPlacements(st.id) > 0"
            flat
            dense
            round
            icon="close"
            class="ec-tap q-ml-xs"
            :aria-label="t('console.faderUnpin')"
            data-testid="console-fader-tray-unpin"
            @click.stop="confirmUnpin(st)"
          />
        </q-chip>
      </div>
    </div>
  </template>
</template>

<script setup>
// The "faders" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import { inject } from 'vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  addToFaders,
  autoFillFaders,
  confirmUnpin,
  currentLayer,
  draftPinned,
  editingFaders,
  fader,
  hiddenFx,
  layerNo,
  litChannels,
  onCellTap,
  onDragEnd,
  onDragStart,
  onDropCell,
  onDropTray,
  onTrayStripTap,
  overSlot,
  overTray,
  pendingStrip,
  placeUnplaced,
  placementCount,
  showUnplaced,
  startFaderEdit,
  stripKindIcon,
  stripState,
  t,
  toggleTrayKind,
  trayKinds,
  trayKindsOn,
  trayPlacements,
  trayQuery,
  trayStrips,
  trayUnplacedOnly,
  unplacedCount,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* copied from ConsolePanel.vue: the panel's scoped styles do not reach a child */
/* The tray chip a phone user tapped is waiting for a fader tap; make that state unmistakable. */
.fader-tray-chip--armed {
  outline: 2px solid var(--q-primary);
  outline-offset: 1px;
}
.fader-bank {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
  gap: 6px;
}
.fader-strip {
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 6px;
  padding: 4px 6px;
  min-height: 62px;
  min-width: 0;
}
.fader-over { outline: 2px solid var(--q-primary); }
/* the item selected on the stage plot: a ring that leaves the strip's own fill and kind colour */
.console-lit { outline: 3px solid var(--ec-info); outline-offset: -3px; }
.fader-tray { border: 1px dashed rgba(255, 255, 255, 0.35); border-radius: 6px; padding: 8px; }
.fader-strip[draggable="true"] { cursor: grab; }
.hidden-fx { border: 1px dashed rgba(255, 255, 255, 0.3); border-radius: 6px; }
.fader-editable { cursor: pointer; outline: 1px dashed rgba(255, 255, 255, 0.35); }
/* strip kind colours; the class is built from the strip's kind (`kind-${st.kind}`) */
.kind-input { background: rgba(63, 135, 63, 0.25); }
.kind-mix { background: rgba(38, 166, 154, 0.25); }
.kind-dca { background: rgba(255, 193, 7, 0.22); }
.kind-fx { background: rgba(156, 39, 176, 0.28); }
.kind-fxsend { background: rgba(233, 30, 99, 0.25); }
.kind-empty { opacity: 0.4; }
</style>
