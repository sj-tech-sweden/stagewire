<template>
  <EcDialog
    :title="title"
    :size="size"
    :close-label="closable ? t('app.actions.close') : ''"
    :maximized="size !== 'sm' && $q.screen.lt.sm"
  >
    <template
      v-if="$slots.title"
      #title
    >
      <slot name="title" />
    </template>
    <slot />
    <template
      v-if="$slots.actions"
      #actions
    >
      <slot name="actions" />
    </template>
  </EcDialog>
</template>

<script setup>
// The dialog of the app: the shared one from @sj-tech-sweden/ui with the texts of this app. Use it for every
// dialog; a side panel (`position="right"`) stays a q-dialog. The title and the buttons (`#actions`) stay in
// view while the content scrolls. On a phone it fills the screen, except the small ones. For a question
// before something is done, use composables/useConfirm.js, and for one with a value composables/usePrompt.js.
// The props of EcDialog and q-dialog, such as `subtitle`, `fill` (as high as the screen) and `persistent`,
// pass through, and so do attributes: a `data-testid` ends up on the dialog.
import { useI18n } from 'vue-i18n';
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue';

defineProps({
  title: { type: String, required: true },
  // 'sm' (420 px), 'md' (560), 'lg' (760), 'xl' (1100) or 'full' (the width of the screen)
  size: { type: String, default: 'md' },
  // Shows a close button at the top. It closes the dialog like a click outside: with
  // `update:modelValue`.
  closable: { type: Boolean, default: false },
});

const { t } = useI18n({ useScope: 'global' });
</script>
