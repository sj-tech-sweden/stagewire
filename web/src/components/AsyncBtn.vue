<template>
  <!-- A q-btn for an action that talks to the server: while `action` runs the button shows its
       spinner and ignores further presses, so a double tap on a slow link saves or creates once,
       not twice (as the new-job dialog does). Every other q-btn prop and attribute passes through. -->
  <q-btn
    v-bind="$attrs"
    :loading="busy || loading"
    @click="run"
  />
</template>

<script setup>
import { ref } from 'vue';

defineOptions({ inheritAttrs: false });

const props = defineProps({
  // The click action. A returned promise keeps the button busy until it settles; errors still
  // propagate (to the caller's own handling or the global error handler).
  action: { type: Function, required: true },
  // Busy for a reason outside this button (e.g. the parent is saving).
  loading: { type: Boolean, default: false },
});

const busy = ref(false);

async function run(event) {
  if (busy.value || props.loading) return;
  busy.value = true;
  try {
    await props.action(event);
  } finally {
    busy.value = false;
  }
}
</script>
