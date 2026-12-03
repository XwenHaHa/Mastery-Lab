import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { formatShortcut, parseShortcut } from '@/utils/hotkey'

/**
 * 隐私遮罩（防窥屏）：把整个窗口盖住，快捷键随时切换。
 * 纯本地 UI 偏好，只存 localStorage，不涉及任何密钥或学习数据。
 */
const STORAGE_KEY = 'mastery-lab:privacy-shield'

export const DEFAULT_SHORTCUT = 'ctrl+shift+h'

export const SHORTCUT_PRESETS: { value: string; label: string }[] = [
  { value: DEFAULT_SHORTCUT, label: formatShortcut(DEFAULT_SHORTCUT) },
  { value: 'ctrl+shift+x', label: formatShortcut('ctrl+shift+x') },
  { value: 'alt+shift+h', label: formatShortcut('alt+shift+h') },
  { value: 'ctrl+alt+h', label: formatShortcut('ctrl+alt+h') },
]

export interface PrivacyPreferences {
  enabled: boolean
  peekOnHover: boolean
  shortcut: string
}

function isPreset(value: unknown): boolean {
  return typeof value === 'string' && SHORTCUT_PRESETS.some((preset) => preset.value === value)
}

export function readPreferences(storage?: Storage | null): PrivacyPreferences {
  const fallback: PrivacyPreferences = { enabled: false, peekOnHover: false, shortcut: DEFAULT_SHORTCUT }
  const target = storage ?? (typeof window === 'undefined' ? null : window.localStorage)
  if (!target) return fallback
  try {
    const raw = target.getItem(STORAGE_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<PrivacyPreferences> | null
    if (!parsed || typeof parsed !== 'object') return fallback
    return {
      enabled: parsed.enabled === true,
      peekOnHover: parsed.peekOnHover === true,
      shortcut: isPreset(parsed.shortcut) ? String(parsed.shortcut) : fallback.shortcut,
    }
  } catch {
    return fallback
  }
}

export const usePrivacyStore = defineStore('privacy', () => {
  const initial = readPreferences()
  const enabled = ref(initial.enabled)
  const peekOnHover = ref(initial.peekOnHover)
  const shortcut = ref(initial.shortcut)

  const shortcutLabel = computed(() => formatShortcut(shortcut.value))
  const hotkeySpec = computed(() => parseShortcut(shortcut.value))

  function persist(): void {
    if (typeof window === 'undefined' || !window.localStorage) return
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ enabled: enabled.value, peekOnHover: peekOnHover.value, shortcut: shortcut.value }),
      )
    } catch {
      /* 隐私模式或存储空间不足时忽略：遮罩仍可在本次会话内使用 */
    }
  }

  /** 立即遮住内容 */
  function conceal(): void {
    enabled.value = true
    persist()
  }

  /** 恢复显示 */
  function reveal(): void {
    enabled.value = false
    persist()
  }

  function toggle(): void {
    enabled.value = !enabled.value
    persist()
  }

  function setPeekOnHover(next: boolean): void {
    peekOnHover.value = next
    persist()
  }

  function setShortcut(next: string): void {
    if (!isPreset(next)) return
    shortcut.value = next
    persist()
  }

  return {
    enabled,
    peekOnHover,
    shortcut,
    shortcutLabel,
    hotkeySpec,
    conceal,
    reveal,
    toggle,
    setPeekOnHover,
    setShortcut,
  }
})
