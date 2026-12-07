<template>
  <div
    class="display-widget"
    :class="`span-${span}`"
    :data-testid="`display-widget-${type}`"
  >
    <div class="display-widget-title">
      {{ t(`display.widgets.${type}`) }}
    </div>
    <template v-if="source === 'planning'">
      <div
        v-for="list in planning"
        :key="list.id"
        class="display-board"
      >
        <div class="display-board-list">
          {{ list.name }}
        </div>
        <div
          v-for="ch in list.channels"
          :key="`${list.id}-${ch.channel_number}`"
          class="display-board-row"
        >
          <span class="display-board-number">{{ ch.channel_number }}</span>
          <span class="display-board-performer">{{ ch.performer_name || '—' }}</span>
          <span class="display-board-source">{{ ch.source_label }}</span>
          <span
            v-if="ch.wireless_pack"
            class="display-board-rf"
          >
            {{ ch.wireless_pack }}<template v-if="ch.wireless_frequency_mhz">
              · {{ ch.wireless_frequency_mhz }} MHz
            </template>
          </span>
        </div>
      </div>
      <div
        v-if="!planning.length"
        class="display-widget-empty"
      >
        {{ t('display.widgets.noPlanning') }}
      </div>
    </template>
    <div
      v-else
      class="display-widget-empty"
    >
      {{ t('display.widgets.waitingLink') }}
    </div>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n';

// One widget of a screen's grid. Planning widgets read the channel lists the server sent with the
// config; link widgets wait for live Link telemetry (phase 2) and say so instead of showing nothing.
const props = defineProps({
  type: { type: String, required: true },
  span: { type: Number, default: 1 },
  source: { type: String, default: 'link' },
  planning: { type: Array, default: () => [] },
});
const { t } = useI18n();
</script>

<style scoped>
.display-widget {
  border: 1px solid var(--ec-border, #2a3438);
  border-radius: 8px;
  padding: 12px 16px;
  min-width: 0;
  background: var(--ec-surface, #151b1e);
}
.display-widget.span-2 {
  grid-column: span 2;
}
.display-widget.span-3 {
  grid-column: span 3;
}
.display-widget.span-4 {
  grid-column: span 4;
}
/* A phone shows one column, so a wide widget takes the full width instead of overflowing. */
@media (max-width: 599px) {
  .display-widget {
    grid-column: auto !important;
  }
}
.display-widget-title {
  font-size: 13px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  opacity: 0.7;
  margin-bottom: 8px;
}
.display-widget-empty {
  opacity: 0.55;
  font-style: italic;
}
.display-board-list {
  font-weight: 600;
  margin-top: 6px;
}
.display-board-row {
  display: grid;
  grid-template-columns: 40px minmax(0, 1.2fr) minmax(0, 1fr) auto;
  gap: 8px;
  font-size: clamp(16px, 2.2vw, 26px);
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.display-board-number {
  opacity: 0.6;
}
.display-board-performer,
.display-board-source {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.display-board-rf {
  font-size: 0.7em;
  opacity: 0.75;
  white-space: nowrap;
}
</style>
