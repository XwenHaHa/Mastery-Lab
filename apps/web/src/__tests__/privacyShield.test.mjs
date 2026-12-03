import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'
import { createPinia, setActivePinia } from 'pinia'

const root = fileURLToPath(new URL('../../', import.meta.url))
const STORAGE_KEY = 'mastery-lab:privacy-shield'
const storage = new Map()
let vite

globalThis.window = {
  localStorage: {
    getItem: (key) => (storage.has(key) ? storage.get(key) : null),
    setItem: (key, value) => storage.set(key, value),
  },
}

/** 回归测试：快捷键必须精确匹配修饰键，长按不重复触发遮罩抖动。 */
test('shield hotkey matches exact modifiers and ignores key repeat', async () => {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { matchesShortcut, formatShortcut, parseShortcut } = await vite.ssrLoadModule('/src/utils/hotkey.ts')

  // 按住 Shift 时浏览器给出大写 'H'
  assert.equal(matchesShortcut({ key: 'H', ctrlKey: true, shiftKey: true }, 'ctrl+shift+h'), true)
  assert.equal(matchesShortcut({ key: 'h', ctrlKey: true }, 'ctrl+shift+h'), false)
  assert.equal(matchesShortcut({ key: 'h', ctrlKey: true, shiftKey: true, altKey: true }, 'ctrl+shift+h'), false)
  assert.equal(matchesShortcut({ key: 'h', ctrlKey: true, shiftKey: true, repeat: true }, 'ctrl+shift+h'), false)
  assert.equal(matchesShortcut({ key: 'h', ctrlKey: true, shiftKey: true, isComposing: true }, 'ctrl+shift+h'), false)
  assert.deepEqual(parseShortcut('alt+shift+h'), { ctrl: false, shift: true, alt: true, meta: false, key: 'h' })
  assert.equal(formatShortcut('ctrl+shift+h'), 'Ctrl + Shift + H')
})

/** 回归测试：遮罩开关与快捷键是本机偏好，刷新后仍保留。 */
test('privacy store persists mask state and rejects unknown shortcuts', async () => {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { usePrivacyStore } = await vite.ssrLoadModule('/src/stores/privacy.ts')
  setActivePinia(createPinia())
  const privacy = usePrivacyStore()

  assert.equal(privacy.enabled, false)
  assert.equal(privacy.shortcutLabel, 'Ctrl + Shift + H')

  privacy.toggle()
  assert.equal(privacy.enabled, true)
  assert.equal(JSON.parse(storage.get(STORAGE_KEY)).enabled, true)

  privacy.setPeekOnHover(true)
  privacy.setShortcut('ctrl+shift+x')
  assert.equal(privacy.shortcutLabel, 'Ctrl + Shift + X')
  assert.deepEqual(JSON.parse(storage.get(STORAGE_KEY)), {
    enabled: true,
    peekOnHover: true,
    shortcut: 'ctrl+shift+x',
  })

  privacy.setShortcut('ctrl+q')
  assert.equal(privacy.shortcut, 'ctrl+shift+x')

  privacy.reveal()
  assert.equal(privacy.enabled, false)
  assert.equal(JSON.parse(storage.get(STORAGE_KEY)).enabled, false)
})

after(async () => {
  await vite?.close()
  delete globalThis.window
})
