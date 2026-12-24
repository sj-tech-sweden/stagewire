<template>
  <q-expansion-item
    dense
    :default-opened="!canPatch"
    icon="cable"
    :label="canPatch ? t('patching.otherCable') : t('workspace.connect')"
    data-testid="inspector-connect-section"
  >
    <div class="q-gutter-sm q-pa-sm">
      <q-select
        v-model="form.srcPort"
        dense
        outlined
        emit-value
        map-options
        :options="sourcePortOptions"
        :label="t('workspace.fromPort')"
      />
      <q-select
        v-model="form.dstId"
        dense
        outlined
        emit-value
        map-options
        :options="otherDevices"
        :label="t('workspace.toDevice')"
        data-testid="connect-to-device"
      />
      <q-select
        v-model="form.dstPort"
        dense
        outlined
        emit-value
        map-options
        :disable="!form.dstId"
        :options="dstPortOptions"
        :label="t('workspace.toPort')"
      />
      <NumberField
        v-model="form.channels"
        live
        nullable
        integer
        :min="1"
        :label="t('workspace.channels')"
      />
      <EcBanner
        v-if="rejected.length"
        tone="danger"
      >
        <div>{{ t('workspace.connectFailed') }}</div>
        <div
          v-for="issue in rejected"
          :key="issue.message"
          class="text-caption"
        >
          {{ issue.message }}
        </div>
        <template #action>
          <q-btn
            flat
            no-caps
            color="white"
            :label="t('workspace.connectForce')"
            @click="connect(true)"
          />
        </template>
      </EcBanner>
      <q-btn
        color="primary"
        no-caps
        :disable="!form.srcPort || !form.dstId || !form.dstPort"
        :label="t('workspace.connectAction')"
        data-testid="connect"
        @click="connect(false)"
      />
      <div
        v-if="deviceConnections.length"
        class="q-mt-sm"
        data-testid="inspector-connections"
      >
        <div class="text-caption text-grey-6 q-mb-xs">
          {{ t('workspace.existingConnections') }}
        </div>
        <q-list
          dense
          bordered
          separator
        >
          <q-item
            v-for="c in deviceConnections"
            :key="c.id"
            :data-direction="c.direction"
            data-testid="inspector-connection"
          >
            <q-item-section
              side
              class="q-pr-xs"
            >
              <q-icon
                :name="c.direction === 'in' ? 'login' : 'logout'"
                size="xs"
                :title="c.direction === 'in' ? t('patching.incoming') : t('patching.outgoing')"
              />
            </q-item-section>
            <q-item-section>
              <div class="text-caption">
                {{ c.fromName }}
                <span class="text-grey-6">{{ c.fromPort }}</span>
                → {{ c.toName }}
                <span class="text-grey-6">{{ c.toPort }}</span>
              </div>
              <div
                v-if="c.patchLabel || c.connector"
                class="text-caption text-grey-5"
              >
                {{ [c.patchLabel, c.connector].filter(Boolean).join(' · ') }}
              </div>
            </q-item-section>
            <q-item-section side>
              <q-btn
                v-if="!readonly"
                flat
                dense
                round
                icon="link_off"
                data-edit
                color="negative"
                :aria-label="t('workspace.removeConnection')"
                data-testid="remove-connection"
                @click="removeConnection(c)"
              />
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </div>
  </q-expansion-item>
</template>

<script setup>
// The inspector's Connect ("Other cable") section: connect a port to another device and list or remove existing connections.
// Split out of DeviceInspector.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import { inject } from 'vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue';
import NumberField from '@/components/NumberField.vue';

const {
  canPatch,
  connect,
  deviceConnections,
  dstPortOptions,
  form,
  otherDevices,
  readonly,
  rejected,
  removeConnection,
  sourcePortOptions,
  t,
} = inject(DEVICE_INSPECTOR);
</script>
