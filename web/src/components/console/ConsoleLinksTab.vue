<template>
  <div class="text-caption text-grey-6 q-mb-sm">
    {{ tp("console.linksHelp") }}
  </div>
  <!-- Pair tiles: link or unlink from here; the Inputs page's Stereo toggle does the same thing
       and both always show the same state (the server keeps one pair, two views of it). -->
  <div
    class="row items-center q-gutter-sm q-mb-sm"
    data-testid="console-pair-tools"
  >
    <q-input
      v-model="pairRange"
      dense
      outlined
      class="col-12 col-sm-5"
      :label="t('console.pairRange')"
      data-testid="console-pair-range"
      @keyup.enter="linkRange"
    />
    <q-btn
      dense
      outline
      color="primary"
      no-caps
      icon="link"
      :label="tp('console.linkRange')"
      :disable="pairBusy || !pairRange"
      data-testid="console-pair-link-range"
      @click="linkRange"
    />
    <q-btn
      dense
      outline
      color="primary"
      no-caps
      icon="link_off"
      data-edit
      :label="tp('console.unlinkRange')"
      :disable="pairBusy || !pairRange"
      data-testid="console-pair-unlink-range"
      @click="unlinkRange"
    />
  </div>
  <!-- The tile grid is the whole UI: number big, the legs' names under it, state by colour. -->
  <div
    class="pair-grid q-mb-md"
    role="group"
    :aria-label="tp('console.tabLinks')"
    data-testid="console-pair-grid"
  >
    <button
      v-for="tile in pairTiles"
      :key="tile.low"
      type="button"
      :class="['pair-tile', `state-${tile.state}`]"
      :disabled="pairBusy"
      :aria-disabled="tile.state === 'blocked' ? 'true' : undefined"
      data-testid="console-pair-tile"
      :data-state="tile.state"
      @click="onTile(tile)"
    >
      <span class="pair-top">
        <q-icon
          :name="tile.state === 'linked' ? 'link' : tile.state === 'blocked' ? 'block' : tile.missing.length ? 'add' : 'link_off'"
          size="14px"
        />
        <span class="pair-num">{{ tile.label }}</span>
      </span>
      <span
        class="pair-names"
        data-testid="console-pair-names"
      >{{ tile.caption || "\u00a0" }}</span>
      <span
        v-if="$q.screen.lt.sm"
        class="pair-hint text-caption"
        data-testid="console-pair-hint"
      >{{ pairHint(tile) }}</span>
      <q-tooltip
        :delay="400"
        anchor="top middle"
        self="bottom middle"
      >
        <div>{{ tile.captionTitle }}</div>
        <div class="text-caption">
          {{ pairHint(tile) }}
        </div>
      </q-tooltip>
    </button>
    <div
      v-if="!pairTiles.length"
      class="text-grey-6"
    >
      {{ t("console.noChannels") }}
    </div>
  </div>
</template>

<script setup>
// The "links" tab of the console panel, split out of ConsolePanel.vue (#378). The panel keeps
// the state, drafts and savers (other tabs share them) and provides them; this file is only
// the tab's markup, so its template is unchanged from when it lived in the panel.
import { inject } from 'vue';
import { CONSOLE_PANEL } from '@/components/console/context';

const {
  linkRange,
  onTile,
  pairBusy,
  pairHint,
  pairRange,
  pairTiles,
  t,
  tp,
  unlinkRange,
} = inject(CONSOLE_PANEL);
</script>

<style scoped>
/* copied from ConsolePanel.vue: the panel's scoped styles do not reach a child */
.pair-hint {
  display: block;
  margin-top: 2px;
  line-height: 1.2;
  opacity: 0.85;
}
.pair-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 4px;
}
.pair-tile {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 2px;
  min-height: 54px;
  padding: 5px 8px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.04);
  color: inherit;
  font: inherit;
  line-height: 1.15;
  text-align: left;
  cursor: pointer;
}
.pair-tile:focus-visible {
  outline: 2px solid var(--q-primary);
  outline-offset: 1px;
}
.pair-tile:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
.pair-tile.state-linked {
  background: var(--q-primary);
  border-color: var(--q-primary);
  color: #fff;
}
/* blocked stays hoverable (aria-disabled, not disabled) so its tooltip can say why */
.pair-tile.state-blocked {
  border-color: var(--q-negative);
  color: var(--q-negative);
  cursor: not-allowed;
  opacity: 0.8;
}
.pair-top {
  display: flex;
  align-items: center;
  gap: 4px;
}
.pair-num {
  font-size: 1.05rem;
  font-weight: 700;
}
.pair-names {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.72rem;
  opacity: 0.9;
}
</style>
