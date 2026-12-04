import { computed, ref } from 'vue'

/** Focus is a temporary overlay, never a mutation of the normal panel preferences. */
export function useClassroomLayout(width = typeof window === 'undefined' ? 1440 : window.innerWidth) {
  const catalogOpen = ref(width >= 980)
  const infoOpen = ref(width >= 1200)
  const sourceOpen = ref(false)
  const composerOpen = ref(true)
  const focusMode = ref(false)
  const focusComposerOpen = ref(false)

  const catalogVisible = computed(() => catalogOpen.value && !focusMode.value)
  const infoVisible = computed(() => infoOpen.value && !focusMode.value)
  const sourceVisible = computed(() => sourceOpen.value && !focusMode.value)
  const composerVisible = computed(() => focusMode.value ? focusComposerOpen.value : composerOpen.value)

  function toggleFocus(): void {
    focusMode.value = !focusMode.value
    focusComposerOpen.value = false
  }

  function setComposerOpen(open: boolean): void {
    if (focusMode.value) focusComposerOpen.value = open
    else composerOpen.value = open
  }

  return {
    catalogOpen, infoOpen, sourceOpen, composerOpen, focusMode,
    catalogVisible, infoVisible, sourceVisible, composerVisible,
    toggleFocus, setComposerOpen,
  }
}
