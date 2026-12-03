<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Hide, View } from '@element-plus/icons-vue'

import { matchesShortcut } from '@/utils/hotkey'
import { usePrivacyStore } from '@/stores/privacy'

/** 全局防窥遮罩：盖住整个窗口，快捷键随时切换，可开启「移入临时查看」。 */
const privacy = usePrivacyStore()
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
    event.stopPropagation()
    privacy.toggle()
    return
  }
  if (event.key === 'Escape' && privacy.enabled) {
    event.preventDefault()
    privacy.reveal()
  }
}

function togglePeekOnHover(value: boolean | string | number): void {
  privacy.setPeekOnHover(Boolean(value))
  if (!privacy.peekOnHover) cancelPeeking()
}

watch(
  () => privacy.enabled,
  (enabled) => {
    if (!enabled) cancelPeeking()
  },
)

onMounted(() => window.addEventListener('keydown', onKeydown, true))

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown, true)
  clearHoverTimer()
})
</script>

<template>
  <Transition name="shield">
    <div
      v-if="privacy.enabled"
      class="shield"
      :class="{ 'is-peeking': peeking }"
      data-testid="privacy-shield"
      @pointermove="onPointerMove"
      @pointerleave="cancelPeeking"
      @click="privacy.reveal()"
    >
      <div class="shield-panel" @click.stop>
        <span class="shield-icon" aria-hidden="true">
          <el-icon :size="20"><Hide /></el-icon>
        </span>
        <h2 class="shield-title">内容已盖住</h2>
        <p class="shield-sub">
          按 <kbd>{{ privacy.shortcutLabel }}</kbd> 或点击任意位置恢复显示
        </p>
        <p v-if="privacy.peekOnHover" class="shield-peek-hint">
          已开启「移入临时查看」：鼠标移到窗口中间即可查看，移到边缘自动恢复遮罩
        </p>

        <div class="shield-actions">
          <el-button type="primary" :icon="View" @click="privacy.reveal()">显示内容</el-button>
          <label class="peek-toggle">
            <el-switch
              :model-value="privacy.peekOnHover"
              size="small"
              @update:model-value="togglePeekOnHover"
            />
            <span>移入临时查看</span>
          </label>
        </div>

        <p class="shield-note">
          遮挡范围是整个窗口 · 快捷键可在「设置 → 隐私遮罩」里改
        </p>

      </div>
    </div>
  </Transition>
</template>

<style scoped>
.shield {
  position: fixed;
  inset: 0;
  z-index: 4000;
  display: grid;
  place-items: center;
  padding: 24px;
  background: color-mix(in srgb, var(--ml-bg) 74%, transparent);
  -webkit-backdrop-filter: blur(26px) saturate(0.75);
  backdrop-filter: blur(26px) saturate(0.75);
  cursor: pointer;
  transition: opacity 160ms ease;
}

.shield.is-peeking {
  opacity: 0;
}

.shield-panel {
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

.shield-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 14px;
  flex-wrap: wrap;
  justify-content: center;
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
  .shield,
  .shield-enter-active,
  .shield-leave-active {
    transition: none;
  }
}
</style>
