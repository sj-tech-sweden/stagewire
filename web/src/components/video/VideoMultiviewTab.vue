<template>
  <div class="row q-col-gutter-sm items-center q-mb-md wrap">
    <div class="col-12 col-sm-5">
      <q-select
        v-model="configDeviceId"
        :options="videoDeviceOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('video.configDevice')"
        data-testid="video-multiview-device"
        @update:model-value="loadVideoConfig"
      />
    </div>
    <div class="col-12 col-sm-auto row q-gutter-sm">
      <q-btn
        flat
        no-caps
        icon="download"
        :label="t('video.applySpecs')"
        :disable="!configDeviceId"
        data-testid="video-multiview-apply-specs"
        @click="applySpecs"
      />
      <q-btn
        flat
        no-caps
        icon="add"
        data-edit
        :label="t('video.addMultiview')"
        :disable="!configDeviceId"
        data-testid="video-multiview-add"
        @click="openAddMultiview"
      />
      <q-btn
        color="primary"
        no-caps
        icon="save"
        data-edit
        :label="t('workspace.save')"
        :disable="!configDeviceId"
        data-testid="video-multiview-save"
        @click="saveVideoConfig"
      />
    </div>
  </div>
  <div
    v-if="!videoConfig.multiviews.length"
    class="text-caption text-grey-6"
  >
    {{ t('video.noMultiviews') }}
  </div>
  <q-card
    v-for="(view, vi) in videoConfig.multiviews"
    :key="view.id"
    flat
    bordered
    class="q-mb-md"
    data-testid="video-multiview-card"
  >
    <q-card-section class="row q-col-gutter-sm items-center wrap">
      <div class="col-12 col-sm-4">
        <q-input
          v-model="view.name"
          dense
          outlined
          :label="t('video.multiviewName')"
          :data-testid="`video-multiview-name-${vi}`"
        />
      </div>
      <div class="col-12 col-sm-3">
        <q-select
          :model-value="view.layout"
          :options="layoutOptions"
          emit-value
          map-options
          outlined
          dense
          :label="t('video.layout')"
          :data-testid="`video-layout-${vi}`"
          @update:model-value="setLayout(view, $event)"
        />
      </div>
      <div class="col-8 col-sm-3">
        <NumberField
          :model-value="view.windows.length"
          integer
          :label="t('video.windows')"
          :data-testid="`video-window-count-${vi}`"
          @update:model-value="(v) => setWindowCount(view, v)"
        />
      </div>
      <div class="col-4 col-sm-2 row justify-end q-gutter-sm">
        <q-btn
          flat
          dense
          round
          icon="auto_fix_high"
          data-edit
          :aria-label="t('video.autofillSources')"
          :data-testid="`video-multiview-autofill-${vi}`"
          @click="autofillSources(view)"
        />
        <q-btn
          flat
          dense
          round
          color="negative"
          icon="delete"
          data-edit
          :aria-label="t('workspace.remove')"
          :data-testid="`video-multiview-delete-${vi}`"
          @click="removeMultiview(vi)"
        />
      </div>
    </q-card-section>
    <q-separator />
    <q-card-section class="q-pb-none">
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ presetOf(view).label }}
      </div>
      <div
        class="mv-preview q-mb-sm"
        :data-testid="`video-multiview-preview-${vi}`"
      >
        <div
          v-for="(indices, quadrant) in quadrantWindowIndices(view)"
          :key="quadrant"
          class="mv-quad"
          :class="{ 'mv-quad-split': indices.length > 1 }"
          :data-testid="`video-multiview-quadrant-${vi}-${quadrant}`"
        >
          <div
            v-for="windowIndex in quadrantWindowIndices(view)[quadrant] || []"
            :key="windowIndex"
            class="mv-preview-cell"
            :class="{ 'mv-preview-selected': selectedWindow?.viewIndex === vi && selectedWindow?.windowIndex === windowIndex }"
            :title="windowTitle(view, windowIndex)"
            :data-testid="`video-preview-window-${vi}-${windowIndex}`"
            @click="openWindowPicker(view, vi, windowIndex)"
          >
            <span class="mv-cell-number">{{ windowIndex + 1 }}</span>
          </div>
        </div>
      </div>
    </q-card-section>
    <q-card-section>
      <div class="row q-col-gutter-sm">
        <div
          v-for="(window, wi) in view.windows"
          :key="window.index"
          class="col-12 col-sm-6 col-md-3"
        >
          <q-card
            flat
            bordered
            data-testid="video-multiview-window"
          >
            <q-card-section class="q-pa-sm">
              <div class="text-caption row items-center justify-between">
                <span>#{{ window.index + 1 }}</span>
                <q-btn
                  flat
                  dense
                  no-caps
                  size="sm"
                  icon="tune"
                  :label="t('video.chooseSource')"
                  :data-testid="`video-window-source-${vi}-${wi}`"
                  @click="openWindowPicker(view, vi, window.index)"
                />
              </div>
              <div
                class="text-caption text-grey-7 q-mt-xs ellipsis"
                :title="sourceLabel(window.source)"
                :data-testid="`video-window-source-label-${vi}-${wi}`"
              >
                {{ sourceLabel(window.source) }}
              </div>
              <q-input
                :model-value="window.label"
                dense
                outlined
                class="q-mt-xs"
                :label="t('video.windowLabel')"
                :data-testid="`video-window-label-${vi}-${wi}`"
                @change="(value) => { window.label = value; window.label_follow = false; scheduleConfigSave(); }"
              />
            </q-card-section>
          </q-card>
        </div>
      </div>
    </q-card-section>
  </q-card>
</template>

<script setup>
// The video plan's multiview tab: each multiview's layout, its window sources and the preview grid.
// Split out of VideoEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import { VIDEO_EDITOR } from '@/components/video/context';
import NumberField from '@/components/NumberField.vue';

const {
  applySpecs,
  autofillSources,
  configDeviceId,
  layoutOptions,
  loadVideoConfig,
  openAddMultiview,
  openWindowPicker,
  presetOf,
  quadrantWindowIndices,
  removeMultiview,
  saveVideoConfig,
  scheduleConfigSave,
  selectedWindow,
  setLayout,
  setWindowCount,
  sourceLabel,
  t,
  videoConfig,
  videoDeviceOptions,
  windowTitle,
} = inject(VIDEO_EDITOR);
</script>

<style scoped>
/* moved from VideoEditor.vue: a parent's scoped styles do not reach a child */
/* The hardware draws a 2x2 quadrant grid; each quadrant is either one large
   view or a 2x2 of small ones. The preview mirrors that exactly. */
.mv-preview {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  max-width: 460px;
}
.mv-quad {
  display: grid;
  gap: 3px;
}
.mv-quad-split {
  grid-template-columns: 1fr 1fr;
}
.mv-preview-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 44px;
  border-radius: 4px;
  background: var(--ec-primary, #3f873f);
  cursor: pointer;
  transition: outline-color 120ms ease;
  outline: 2px solid transparent;
}
.mv-quad-split .mv-preview-cell {
  height: 20px;
  background: var(--ec-surface-500, #40574a);
}
.mv-preview-cell:hover {
  filter: brightness(1.2);
}
.mv-preview-selected {
  outline-color: var(--ec-accent, #35a853);
}
.mv-cell-number {
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  line-height: 1;
}
@media (max-width: 599px) {
  .mv-preview { max-width: 100%; }
  .mv-preview-cell { height: 52px; }
  .mv-quad-split .mv-preview-cell { height: 30px; }
}
</style>
