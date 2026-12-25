<template>
  <q-card
    v-if="device.kind === 'wireless_receiver' && !venueId"
    flat
    bordered
    class="q-mb-md"
    data-testid="inspector-shure"
  >
    <q-card-section>
      <div class="text-subtitle2">
        {{ t('shure.title') }}
      </div>
      <div class="text-caption text-grey-7 q-mb-xs">
        {{ shureAttrs.model || '—' }}
        <template v-if="shureAttrs.rf_band">
          · {{ shureAttrs.rf_band }}
        </template>
        <template v-if="shureAttrs.ip">
          · {{ shureAttrs.ip }}
        </template>
        · {{ shureAttrs.channel_count || 1 }} ch
      </div>
      <EcStatusChip
        v-if="shureLive"
        :tone="shureLive.reachable ? 'success' : 'danger'"
        data-testid="inspector-shure-live"
      >
        {{ shureLive.reachable ? t('shure.reachable') : t('shure.offline') }}
      </EcStatusChip>
      <q-chip
        v-else
        dense
        outline
        class="text-grey-7"
        data-testid="inspector-shure-waiting"
      >
        {{ t('shure.noLiveReading') }}
      </q-chip>
      <div
        v-if="shureLive?.firmware"
        class="text-caption text-grey-7 q-mt-xs"
      >
        {{ shureLive.firmware }}
      </div>
      <div
        v-if="shureLive?.error"
        class="text-caption text-negative"
      >
        {{ shureLive.error }}
      </div>
      <q-list
        v-if="shureLive?.channels?.length"
        separator
        dense
        class="q-mt-xs"
      >
        <q-item
          v-for="ch in shureLive.channels"
          :key="ch.channel"
          :data-testid="`inspector-shure-channel-${ch.channel}`"
        >
          <q-item-section>
            <q-item-label>
              {{ t('shure.slotN', { n: ch.channel }) }} ·
              {{ ch.frequency_mhz != null ? `${ch.frequency_mhz} MHz` : '—' }}
            </q-item-label>
            <q-item-label caption>
              {{ t('shure.colGroup') }} {{ ch.group || '—' }} ·
              {{ t('shure.colChannel') }} {{ ch.channel_number || '—' }}
            </q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
      <div
        v-if="shureAttrs.observed?.observed_at"
        class="text-caption text-grey-7 q-mt-xs"
        data-testid="inspector-shure-observed"
      >
        {{ t('shure.lastSaved', { time: shureAttrs.observed.observed_at }) }}
      </div>
    </q-card-section>
  </q-card>
</template>

<script setup>
// The inspector's Shure wireless receiver card: the configured unit, live status and the last saved snapshot.
// Split out of DeviceInspector.vue (#378): the page keeps the state and provides it; this file is
// the markup only, unchanged from when it lived in the page.
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import { inject } from 'vue';
import { DEVICE_INSPECTOR } from '@/components/inspector/context';

const {
  device,
  shureAttrs,
  shureLive,
  t,
  venueId,
} = inject(DEVICE_INSPECTOR);
</script>
