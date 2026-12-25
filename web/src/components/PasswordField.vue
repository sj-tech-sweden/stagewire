<template>
  <EcPasswordField :labels="{ show: t('common.showPassword'), hide: t('common.hidePassword') }" />
</template>

<script setup>
// The password field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. Use it
// for every password, token and other secret; it has a button that shows what is typed. Set `autocomplete`
// to "current-password" or "new-password", so that password managers know what to do. The props of q-input
// pass through.
import { useI18n } from 'vue-i18n';
import EcPasswordField from '@sj-tech-sweden/ui/vue/EcPasswordField.vue';

const { t } = useI18n({ useScope: 'global' });
</script>
