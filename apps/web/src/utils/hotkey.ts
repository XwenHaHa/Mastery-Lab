/** 快捷键工具：把 "ctrl+shift+h" 这类声明解析成可匹配键盘事件的形式，并生成展示文案。 */

const MODIFIER_ALIASES: Record<string, 'ctrl' | 'shift' | 'alt' | 'meta'> = {
  ctrl: 'ctrl',
  control: 'ctrl',
  shift: 'shift',
  alt: 'alt',
  option: 'alt',
  meta: 'meta',
  cmd: 'meta',
  command: 'meta',
  win: 'meta',
  super: 'meta',
}

const KEY_LABELS: Record<string, string> = {
  space: 'Space',
  escape: 'Esc',
  enter: 'Enter',
  tab: 'Tab',
}

export interface ShortcutSpec {
  ctrl: boolean
  shift: boolean
  alt: boolean
  meta: boolean
  key: string
}

export interface ShortcutEventLike {
  key: string
  ctrlKey?: boolean
  shiftKey?: boolean
  altKey?: boolean
  metaKey?: boolean
  repeat?: boolean
  isComposing?: boolean
}

function normalizeKey(raw: string): string {
  const key = raw.trim().toLowerCase()
  if (key === 'space' || key === 'spacebar' || key === ' ') return 'space'
  if (key === 'esc') return 'escape'
  return key
}

/** "ctrl+shift+h" → { ctrl: true, shift: true, alt: false, meta: false, key: 'h' } */
export function parseShortcut(spec: string): ShortcutSpec {
  const parsed: ShortcutSpec = { ctrl: false, shift: false, alt: false, meta: false, key: '' }
  for (const rawToken of String(spec ?? '').split('+')) {
    const token = rawToken.trim().toLowerCase()
    if (!token) continue
    const modifier = MODIFIER_ALIASES[token]
    if (modifier) {
      parsed[modifier] = true
      continue
    }
    parsed.key = normalizeKey(token)
  }
  return parsed
}

/** 键盘事件是否精确命中该快捷键（修饰键必须完全一致，长按与输入法组合态不触发）。 */
export function matchesShortcut(event: ShortcutEventLike, spec: string): boolean {
  if (!event || event.repeat || event.isComposing) return false
  const parsed = parseShortcut(spec)
  if (!parsed.key) return false
  if (normalizeKey(event.key ?? '') !== parsed.key) return false
  return (
    parsed.ctrl === Boolean(event.ctrlKey) &&
    parsed.shift === Boolean(event.shiftKey) &&
    parsed.alt === Boolean(event.altKey) &&
    parsed.meta === Boolean(event.metaKey)
  )
}

/** 生成展示文案：ctrl+shift+h → "Ctrl + Shift + H" */
export function formatShortcut(spec: string): string {
  const parsed = parseShortcut(spec)
  const parts: string[] = []
  if (parsed.ctrl) parts.push('Ctrl')
  if (parsed.alt) parts.push('Alt')
  if (parsed.shift) parts.push('Shift')
  if (parsed.meta) parts.push('Meta')
  if (parsed.key) parts.push(KEY_LABELS[parsed.key] ?? parsed.key.toUpperCase())
  return parts.join(' + ')
}
