<template>
  <router-view />
</template>

<script setup>
import { watch } from 'vue';
import { Notify } from 'quasar';
import { useI18n } from 'vue-i18n';
import { applyUpdate, swUpdate } from '@/utils/offline/swUpdate';
import { useAuthStore } from '@/stores/auth';
import { useStockwireStore } from '@/stores/stockwire';
import { useNetboxStore } from '@/stores/netbox';

// Load the integration flags once the user is authenticated so every component can gate its
// integration-dependent UI on `*.isEnabled`. The watcher fires immediately (covers a fresh load
// where the token is already present) and again after a successful login.
const auth = useAuthStore();
const stockwire = useStockwireStore();
const netbox = useNetboxStore();

watch(
  () => auth.isAuthenticated,
  (authed) => {
    if (authed) {
      stockwire.loadIntegration();
      netbox.loadIntegration();
    }
  },
  { immediate: true },
);

// A new deploy was installed by the service worker (src-pwa/register-sw.js): offer to reload into
// it. It stays until used, so a sound engineer mid-show picks the moment.
const { t } = useI18n({ useScope: 'global' });
watch(
  () => swUpdate.waiting,
  (waiting) => {
    if (!waiting) return;
    Notify.create({
      message: t('offline.updated'),
      icon: 'system_update',
      color: 'primary',
      timeout: 0,
      position: 'bottom',
      attrs: { 'data-testid': 'app-update' },
      actions: [{ label: t('offline.reload'), color: 'white', handler: applyUpdate }],
    });
  },
);
</script>
