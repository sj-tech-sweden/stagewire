<template>
  <EcCopyField
    :value="value"
    :labels="{
      copy: copyLabel || t('common.copy'),
      copied: t('common.copied'),
      failed: t('common.copyFailed'),
    }"
  />
</template>

<script setup>
// A link, a token or another text to copy: the shared field from @sj-tech-sweden/ui with the texts of this
// app. The field says itself that the text is copied, so no notice is needed. The props of q-input, such as
// `label`, pass through.
import { useI18n } from 'vue-i18n';
import EcCopyField from '@sj-tech-sweden/ui/vue/EcCopyField.vue';

defineProps({
  value: { type: String, default: '' },
  // Says what is copied, for the button: "Copy link"
  copyLabel: { type: String, default: '' },
});

const { t } = useI18n({ useScope: 'global' });
</script>
