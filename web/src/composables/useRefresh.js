import { onBeforeUnmount, onMounted } from 'vue';

/** Run `refresh` every `seconds` while the component is shown and its browser tab is in view. */
export function useRefresh(refresh, seconds) {
  let timer = null;
  onMounted(() => {
    timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        await refresh();
      } catch {
        // What is shown stays until the next try.
      }
    }, seconds * 1000);
  });
  onBeforeUnmount(() => clearInterval(timer));
}
