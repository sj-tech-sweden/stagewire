<template>
  <!-- One built-in preset icon. The path is a local 24x24 SVG string drawn with currentColor, so
       it inherits the item's colour, stays crisp at any size and works offline. Unlike a Material
       Icon ligature it can also be handed to Konva.Path on the canvas. -->
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    :style="{ color }"
    aria-hidden="true"
    focusable="false"
  >
    <path
      :d="path"
      stroke="currentColor"
      :stroke-width="strokeWidth"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
</template>

<script setup>
defineProps({
  path: { type: String, required: true },
  size: { type: [Number, String], default: 24 },
  // 'currentColor' keeps theming with the surrounding item (dropdown row, inspector, export).
  color: { type: String, default: 'currentColor' },
  strokeWidth: { type: Number, default: 1.6 },
});
</script>
