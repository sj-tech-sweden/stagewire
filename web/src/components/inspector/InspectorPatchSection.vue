<template>
  <q-expansion-item
    v-if="canPatch && !readonly"
    dense
    default-opened
    icon="settings_input_component"
    :label="t('patching.section')"
    data-testid="inspector-patch-section"
  >
    <div class="q-gutter-sm q-pa-sm">
      <q-btn-toggle
        v-model="patchForm.way"
        spread
        no-caps
        dense
        toggle-color="primary"
        :options="[
          { label: t('patching.fromThis'), value: 'from' },
          { label: t('patching.intoThis'), value: 'into' },
        ]"
        data-testid="patch-direction"
      />
      <!-- written in signal order: the sending end first, the receiving end second -->
      <div class="text-caption text-grey-6">
        {{ patchForm.way === 'from' ? t('patching.fromSocketOf', { name: device.name }) : t('patching.fromOther') }}
      </div>
      <SocketPicker
        v-if="patchForm.way === 'from'"
        v-model="patchForm.mine"
        :sockets="jobSockets"
        direction="out"
        :fixed-device="device.id"
        :owner-id="patchForm.owner?.id || null"
        data-testid="patch-this-side"
      />
      <SocketPicker
        v-else
        v-model="patchForm.other"
        :sockets="jobSockets"
        direction="out"
        :device-ids="otherSocketDevices"
        :owner-id="patchForm.owner?.id || null"
        data-testid="patch-other-side"
      />
      <q-icon
        name="south"
        size="sm"
        class="block q-mx-auto text-grey-6"
      />
      <div class="text-caption text-grey-6">
        {{ patchForm.way === 'into' ? t('patching.intoSocketOf', { name: device.name }) : t('patching.intoOther') }}
      </div>
      <SocketPicker
        v-if="patchForm.way === 'into'"
        v-model="patchForm.mine"
        :sockets="jobSockets"
        direction="in"
        :fixed-device="device.id"
        :owner-id="patchForm.owner?.id || null"
        data-testid="patch-this-side"
      />
      <SocketPicker
        v-else
        v-model="patchForm.other"
        :sockets="jobSockets"
        direction="in"
        :device-ids="otherSocketDevices"
        :owner-id="patchForm.owner?.id || null"
        data-testid="patch-other-side"
      />
      <q-select
        v-model="patchForm.owner"
        dense
        outlined
        :options="ownerOptions"
        option-value="id"
        option-label="label"
        :label="t('patching.forOwner')"
        :hint="t('patching.forOwnerHint')"
        data-testid="patch-owner"
      />
      <q-btn
        color="primary"
        no-caps
        :disable="!patchForm.mine || !patchForm.other"
        :loading="patching"
        :label="t('patching.patchAction')"
        data-testid="patch-submit"
        @click="submitPatch"
      />
    </div>
  </q-expansion-item>
</template>

<script setup>
// The inspector's Patch section: one exact socket on each end, written into the graph as a cable.
// Split out of DeviceInspector.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import SocketPicker from '@/components/SocketPicker.vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';

const {
  canPatch,
  device,
  jobSockets,
  otherSocketDevices,
  ownerOptions,
  patchForm,
  patching,
  readonly,
  submitPatch,
  t,
} = inject(DEVICE_INSPECTOR);
</script>
