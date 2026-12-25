<template>
  <EcScan
    :labels="labels"
    :active="active"
    @captured="(code) => emit('captured', code)"
  />
</template>

<script setup>
// The shared scanner (typed, camera, NFC) with this app's texts.
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import EcScan from '@sj-tech-sweden/ui/vue/EcScan.vue';

defineProps({
  // Off while the scanner is out of sight: the camera then stops.
  active: { type: Boolean, default: true },
});
const emit = defineEmits(['captured']);

const { t } = useI18n();
const labels = computed(() => ({
  type: t('workspace.scan.keyboard'),
  camera: t('workspace.scan.camera'),
  nfc: t('workspace.scan.nfc'),
  input: t('workspace.scan.enterCode'),
  hint: t('workspace.scan.hint'),
  apply: t('workspace.scan.useCode'),
  aim: t('workspace.scan.pointCamera'),
  tap: t('workspace.scan.nfcReady'),
  again: t('workspace.scan.again'),
  cameraFailed: t('workspace.scan.cameraFailed'),
  nfcFailed: t('workspace.scan.nfcFailed'),
  nfcEmpty: t('workspace.scan.nfcEmpty'),
}));
</script>
