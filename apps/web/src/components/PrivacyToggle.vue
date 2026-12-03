<script setup lang="ts">
import { Hide, View } from '@element-plus/icons-vue'
import { usePrivacyStore } from '@/stores/privacy'

const privacy = usePrivacyStore()
</script>

<template>
  <button
    class="privacy-toggle"
    :class="{ 'is-on': privacy.enabled }"
    type="button"
    :aria-label="privacy.enabled ? '恢复显示' : '遮住整个窗口'"
    :aria-pressed="privacy.enabled"
    :title="`${privacy.enabled ? '恢复显示' : '遮住整个窗口'}（${privacy.shortcutLabel}）`"
    @click="privacy.toggle()"
  >
    <el-icon :size="15"><Hide v-if="privacy.enabled" /><View v-else /></el-icon>
  </button>
</template>

<style scoped>
.privacy-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  height: 30px;
  padding: 0 10px;
  border-radius: var(--ml-radius-sm);
  border: 1px solid transparent;
  background: transparent;
  color: var(--ml-text-2);
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease, border-color 0.12s ease;
}

.privacy-toggle:hover,
.privacy-toggle:focus-visible {
  background: var(--ml-surface-2);
  border-color: var(--ml-border);
  color: var(--ml-text);
}

.privacy-toggle.is-on {
  color: var(--ml-accent);
  background: var(--ml-accent-weak);
  border-color: var(--ml-border-strong);
}
</style>
