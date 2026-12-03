<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Hide, View } from '@element-plus/icons-vue'
import { useRoute } from 'vue-router'

import { matchesShortcut } from '@/utils/hotkey'
import { usePrivacyStore } from '@/stores/privacy'

/** 全局防窥遮罩：盖住整个窗口，快捷键随时切换，可开启「移入临时查看」。 */
const privacy = usePrivacyStore()
const route = useRoute()
const peeking = ref(false)
let hoverTimer: number | undefined

function clearHoverTimer(): void {
  if (hoverTimer !== undefined) {
    window.clearTimeout(hoverTimer)
    hoverTimer = undefined
  }
}

function schedulePeeking(): void {
  if (!privacy.enabled || !privacy.peekOnHover) return
  // pointermove 会连续触发，只在尚未显示时排一次延时
  if (peeking.value || hoverTimer !== undefined) return
  hoverTimer = window.setTimeout(() => {
    peeking.value = true
    hoverTimer = undefined
  }, 140)
}

function cancelPeeking(): void {
  clearHoverTimer()
  peeking.value = false
}

/**
 * 「移入临时查看」的判定区域：窗口中间一块，靠边（工具栏/侧栏/边缘）即恢复遮罩。
 * 全屏遮罩下 pointerleave 只有移出窗口才触发，所以用坐标判定而不是依赖 enter/leave。
 */
const PEEK_INSET = 56

function onPointerMove(event: PointerEvent): void {
  if (!privacy.enabled || !privacy.peekOnHover) return
  // Touch taps are not hover; controls must remain safe to reach and operate.
  if (event.pointerType !== 'mouse' || (event.target instanceof Element && event.target.closest('.shield-controls'))) {
    cancelPeeking()
    return
  }
  const insidePeekArea =
    event.clientX > PEEK_INSET &&
    event.clientY > PEEK_INSET &&
    event.clientX < window.innerWidth - PEEK_INSET &&
    event.clientY < window.innerHeight - PEEK_INSET
  if (insidePeekArea) schedulePeeking()
  else cancelPeeking()
}

function onKeydown(event: KeyboardEvent): void {
  if (matchesShortcut(event, privacy.shortcut)) {
    event.preventDefault()
    event.stopImmediatePropagation()
    privacy.toggle()
    return
  }
  if (event.key === 'Escape' && privacy.enabled) {
    event.preventDefault()
    // Restore the shield only; do not also close an underlying dialog/image viewer.
    event.stopImmediatePropagation()
    privacy.reveal()
  }
}

function togglePeekOnHover(value: boolean | string | number): void {
  privacy.setPeekOnHover(Boolean(value))
  if (!privacy.peekOnHover) cancelPeeking()
}

// The shield survives navigation: temporary peeking must not reveal the next page.
watch([() => privacy.enabled, () => privacy.peekOnHover, () => route.fullPath], cancelPeeking)

onMounted(() => {
  window.addEventListener('keydown', onKeydown, true)
  window.addEventListener('blur', cancelPeeking)
  document.addEventListener('visibilitychange', cancelPeeking)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown, true)
  window.removeEventListener('blur', cancelPeeking)
  document.removeEventListener('visibilitychange', cancelPeeking)
  clearHoverTimer()
})
</script>

<template>
  <Teleport to="body">
    <Transition name="shield">
      <div
        v-if="privacy.enabled"
        class="shield"
        :class="{ 'is-peeking': peeking }"
        data-testid="privacy-shield"
        @pointermove="onPointerMove"
        @pointerleave="cancelPeeking"
      >
        <div class="shield-backdrop" aria-hidden="true" />
        <div class="shield-panel" :aria-hidden="peeking">
          <span class="shield-icon" aria-hidden="true">
            <el-icon :size="20"><Hide /></el-icon>
          </span>
          <h2 class="shield-title">内容已盖住</h2>
          <p class="shield-sub">
            按 <kbd>{{ privacy.shortcutLabel }}</kbd> 或点击「显示内容」解除遮罩
          </p>
          <p v-if="privacy.peekOnHover" class="shield-peek-hint">
            移到页面中间临时查看，移到边缘或下方控制栏恢复遮挡。随时可在下方关闭临时查看，不会解除遮罩。
          </p>

          <p class="shield-note">
            遮挡范围是整个窗口 · 快捷键可在「设置 → 隐私遮罩」里改
          </p>

        </div>
        <!-- Controls never fade with the backdrop, including while temporarily peeking. -->
        <div
          class="shield-controls"
          role="group"
          aria-label="隐私遮罩控制"
          @pointerenter="cancelPeeking"
          @pointermove.stop="cancelPeeking"
          @focusin="cancelPeeking"
          @click.stop
        >
          <span class="controls-status"><el-icon :size="14"><Hide /></el-icon>遮罩保持开启</span>
          <label class="peek-toggle">
            <el-switch
              :model-value="privacy.peekOnHover"
              aria-label="移入临时查看"
              size="small"
              @update:model-value="togglePeekOnHover"
            />
            <span>移入临时查看</span>
          </label>
          <el-button type="primary" :icon="View" @click="privacy.reveal()">显示内容</el-button>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.shield {
  position: fixed;
  inset: 0;
  /* Above teleported dialogs, drawers, and PDF image viewers. */
  z-index: 2147483647;
  display: grid;
  place-items: center;
  padding: 24px 24px 140px;
  cursor: default;
}

.shield-backdrop {
  position: absolute;
  inset: 0;
  background: color-mix(in srgb, var(--ml-bg) 74%, transparent);
  -webkit-backdrop-filter: blur(26px) saturate(0.75);
  backdrop-filter: blur(26px) saturate(0.75);
  pointer-events: none;
  transition: opacity 160ms ease;
}

.shield.is-peeking .shield-backdrop,
.shield.is-peeking .shield-panel {
  opacity: 0;
}

.shield-panel {
  position: relative;
  pointer-events: none;
  transition: opacity 160ms ease;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  max-width: 380px;
  padding: 30px 34px 26px;
  text-align: center;
  border-radius: var(--ml-radius-lg, 14px);
  border: 1px solid var(--ml-border);
  background: color-mix(in srgb, var(--ml-surface) 92%, transparent);
  box-shadow: var(--ml-shadow-panel);
  cursor: default;
}

.shield-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  margin-bottom: 6px;
  border-radius: 50%;
  color: var(--ml-accent);
  background: var(--ml-accent-weak);
  border: 1px solid var(--ml-border-strong);
}

.shield-title {
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.shield-peek-hint {
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--ml-accent);
}

.shield-sub {
  font-size: 12.5px;
  color: var(--ml-text-2);
}

.shield-sub kbd,
.shield-note kbd {
  padding: 1px 5px;
  border-radius: 5px;
  border: 1px solid var(--ml-border);
  background: var(--ml-surface-2);
  color: var(--ml-text);
  font-family: var(--ml-font-mono);
  font-size: 11.5px;
}

.shield-controls {
  position: absolute;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 14px;
  width: max-content;
  max-width: calc(100% - 48px);
  padding: 14px 18px;
  border: 1px solid var(--ml-border-strong);
  border-radius: var(--ml-radius-lg, 14px);
  background: var(--ml-surface);
  box-shadow: var(--ml-shadow-panel);
}

.controls-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ml-text-2);
  font-size: 12px;
  white-space: nowrap;
}

.peek-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--ml-text-2);
  cursor: pointer;
}

.shield-note {
  margin-top: 16px;
  font-size: 11.5px;
  color: var(--ml-text-3);
}

.shield-enter-active,
.shield-leave-active {
  transition: opacity 160ms ease;
}

.shield-enter-from,
.shield-leave-to {
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .shield-backdrop,
  .shield-panel,
  .shield-enter-active,
  .shield-leave-active {
    transition: none;
  }
}
</style>
