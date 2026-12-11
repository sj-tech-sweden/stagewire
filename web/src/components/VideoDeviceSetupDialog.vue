<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="$q.screen.lt.sm"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <q-card style="width: min(560px, 95vw)">
      <q-card-section class="text-h6">
        {{ t('video.setupTitle') }}
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div class="text-caption text-grey-7 q-mb-sm">
          {{ t('syncUtilities.setupDeviceHint') }}
        </div>
        <q-select
          v-model="selectedId"
          :options="deviceOptions"
          emit-value
          map-options
          outlined
          dense
          :label="t('syncUtilities.linkedDevice')"
          data-testid="video-device-setup-device"
          @update:model-value="onDeviceChange"
        />
        <q-input
          v-if="selectedId"
          v-model="host"
          outlined
          dense
          :label="t('video.atemHost')"
          data-testid="video-device-setup-host"
          class="q-mt-sm"
        />
        <q-input
          v-if="selectedId"
          v-model="model"
          outlined
          dense
          :label="t('video.atemModel')"
          data-testid="video-device-setup-model"
          class="q-mt-sm"
        />
        <div
          v-if="selectedId"
          class="row items-center q-gutter-sm q-mt-md"
        >
          <q-btn
            flat
            no-caps
            icon="search"
            :label="t('video.setupDiscover')"
            :loading="discovering"
            data-testid="video-device-setup-discover"
            @click="runDiscovery"
          />
        </div>
        <q-list
          v-if="results.length"
          separator
          class="q-mt-sm"
        >
          <q-item
            v-for="device in results"
            :key="device.identifier"
            clickable
            :data-testid="`video-device-setup-result-${device.identifier}`"
            @click="chooseResult(device)"
          >
            <q-item-section>
              <q-item-label>{{ device.payload?.hostname || device.identifier }}</q-item-label>
              <q-item-label caption>
                {{ device.payload?.model || device.payload?.ip || device.identifier }}
              </q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
        <div
          v-else-if="deviceId"
          class="text-caption text-grey-6 q-mt-sm"
        >
          {{ t('video.setupNoResults') }}
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn
          v-close-popup
          flat
          no-caps
          :label="t('syncUtilities.cancel')"
        />
        <AsyncBtn
          color="primary"
          no-caps
          :label="t('workspace.save')"
          :disable="!selectedId"
          data-testid="video-device-setup-save"
          :action="save"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import AsyncBtn from '@/components/AsyncBtn.vue';
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useQuasar } from 'quasar';
import { api } from '@/boot/api';
import { apiErrorText } from '@/utils/errors';
import { useSyncUtilitiesStore } from '@/stores/syncUtilities';
import { useSyncUtilitiesSocket } from '@/composables/useSyncUtilitiesSocket';

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  utilityId: { type: String, default: null },
  deviceId: { type: String, default: null },
});
const emit = defineEmits(['update:modelValue', 'saved']);
const { t } = useI18n();
const $q = useQuasar();
const store = useSyncUtilitiesStore();
const selectedId = ref(props.deviceId);
const host = ref('');
const model = ref('');
const results = ref([]);
const discovering = ref(false);
let requestId = null;

const deviceOptions = computed(() =>
  store.videoSetupDevices.map((device) => ({ label: device.label, value: device.value }))
);

useSyncUtilitiesSocket((event) => {
  if (event.type === 'video.discovery.result' && event.payload?.request_id === requestId) {
    results.value = event.payload.devices || [];
    discovering.value = false;
  }
  store.applyEvent(event);
});

function onDeviceChange(id) {
  const device = store.videoSetupDevices.find((item) => item.value === id);
  host.value = device?.host || '';
  model.value = device?.model || '';
}

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return;
    results.value = [];
    if (!props.utilityId) return;
    await store.loadVideoSetupDevices(props.utilityId);
    selectedId.value = props.deviceId || deviceOptions.value[0]?.value || null;
    onDeviceChange(selectedId.value);
  }
);

async function runDiscovery() {
  if (!props.utilityId) return;
  discovering.value = true;
  results.value = [];
  try {
    const { data } = await api.post('/sync/video/discover', {
      utility_id: props.utilityId,
      kind: 'atem',
    });
    requestId = data.request_id;
    const { data: stored } = await api.get('/sync/video/discovery', {
      params: { utility_id: props.utilityId, kind: 'atem' },
    });
    results.value = stored;
    setTimeout(() => { discovering.value = false; }, 8000);
  } catch (err) {
    discovering.value = false;
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}

function chooseResult(device) {
  host.value = device.payload?.ip || device.identifier;
  model.value = device.payload?.model || device.payload?.hostname || '';
}

async function save() {
  const device = store.videoSetupDevices.find((item) => item.value === selectedId.value);
  if (!device) return;
  try {
    await store.saveVideoDeviceSetup({
      jobId: device.jobId,
      deviceId: device.value,
      atemHost: host.value,
      atemModel: model.value,
    });
    emit('saved');
    emit('update:modelValue', false);
    $q.notify({ type: 'positive', message: t('video.setupSaved') });
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) });
  }
}
</script>
