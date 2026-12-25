<template>
  <EcSelect
    :empty-label="t('console.pickerNone')"
    :new-label="newLabel || (allowNew ? (text) => t('app.searchAdd', { text }) : undefined)"
    :allow-new="allowNew"
  />
</template>

<script setup>
// The list of the app that is searched by typing: the shared one from @sj-tech-sweden/ui with the texts of this
// app. `options` are texts or { label, value, caption, icon, disable }, and the value is a plain value.
// - `allow-new`: a typed text that is not in the list can be used as the value
// - `:new-label` and `@create`: the page makes the new venue, device or preset, and selects it
// - `remote` and `@search`: the page searches the server and gives new options
// A list that shows more than a name and a caption, such as status labels, is still a q-select.
import { useI18n } from 'vue-i18n';
import EcSelect from '@sj-tech-sweden/ui/vue/EcSelect.vue';

defineProps({
  allowNew: { type: Boolean, default: false },
  newLabel: { type: Function, default: undefined },
});

const { t } = useI18n({ useScope: 'global' });
</script>
