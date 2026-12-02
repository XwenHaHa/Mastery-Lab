import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'
import { createPinia, setActivePinia } from 'pinia'

const root = fileURLToPath(new URL('../../', import.meta.url))
let vite

test('new installations use the light learning-space theme', async () => {
  const documentRoot = { classList: { toggle() {} }, dataset: {} }
  globalThis.document = { documentElement: documentRoot }
  globalThis.window = {
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
  }

  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { useThemeStore } = await vite.ssrLoadModule('/src/stores/theme.ts')
  setActivePinia(createPinia())
  const theme = useThemeStore()
  theme.init()

  assert.equal(theme.mode, 'light')
  assert.equal(theme.resolved, 'light')
  assert.equal(documentRoot.dataset.theme, 'light')
})

after(async () => {
  await vite?.close()
  delete globalThis.document
  delete globalThis.window
})
