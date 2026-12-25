<template>
  <div class="row q-col-gutter-sm items-center">
    <div class="col-12 col-sm-4">
      <q-select
        v-model="configDeviceId"
        :options="videoDeviceOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('video.configDevice')"
        data-testid="video-config-device"
        @update:model-value="loadVideoConfig"
      />
    </div>
    <div class="col-12 col-sm-3">
      <q-select
        v-model="videoConfig.system_standard"
        :options="standardOptions"
        outlined
        dense
        clearable
        :label="t('video.systemStandard')"
        data-testid="video-system-standard"
        @update:model-value="scheduleConfigSave"
      />
    </div>
    <div class="col-12 col-sm-3">
      <q-toggle
        v-model="videoConfig.per_input_scalers"
        :label="t('video.perInputScalers')"
        data-testid="video-per-input-scalers"
        @update:model-value="scheduleConfigSave"
      />
    </div>
    <div class="col-12 col-sm-auto row q-gutter-sm">
      <q-btn
        flat
        no-caps
        icon="download"
        :label="t('video.applySpecs')"
        :disable="!configDeviceId"
        data-testid="video-apply-specs"
        @click="applySpecs"
      />
      <q-btn
        color="primary"
        no-caps
        icon="save"
        data-edit
        :label="t('workspace.save')"
        :disable="!configDeviceId"
        data-testid="video-config-save"
        @click="saveVideoConfig"
      />
    </div>
  </div>
  <div class="text-caption text-grey-7 q-mt-sm">
    {{ t('video.portCount', { n: videoConfig.ports.length }) }} ·
    {{ t('video.busCount', { n: videoConfig.buses.length }) }}
  </div>
  <q-list
    v-if="videoConfig.buses.length"
    separator
    class="q-mt-sm"
  >
    <q-item
      v-for="(bus, index) in videoConfig.buses"
      :key="bus.id"
      data-testid="video-bus-row"
    >
      <q-item-section>
        <q-item-label>{{ bus.name || `${bus.kind} ${bus.index}` }}</q-item-label>
        <q-item-label caption>
          {{ bus.kind }}
        </q-item-label>
      </q-item-section>
      <q-item-section side>
        <q-input
          v-model="bus.source"
          dense
          outlined
          :label="t('video.busSource')"
          :data-testid="`video-bus-source-${index}`"
          @change="scheduleConfigSave"
        />
      </q-item-section>
    </q-item>
  </q-list>
  <EcEmptyState
    v-else
    dense
    :text="t('video.noBuses')"
  />
</template>

<script setup>
// The video plan's switcher tab: the configured device's system standard, bus sources and scalers.
// Split out of VideoEditor.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue';
import { inject } from 'vue';
import { VIDEO_EDITOR } from '@/components/video/context';

const {
  applySpecs,
  configDeviceId,
  loadVideoConfig,
  saveVideoConfig,
  scheduleConfigSave,
  standardOptions,
  t,
  videoConfig,
  videoDeviceOptions,
} = inject(VIDEO_EDITOR);
</script>
