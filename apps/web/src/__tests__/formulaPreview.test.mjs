import assert from 'node:assert/strict'
import { test, after } from 'node:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
let vite

test('structured source preview renders inline formulas but escapes malformed LaTeX', async () => {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { default: Component } = await vite.ssrLoadModule('/src/components/SourceDocumentInline.vue')
  const html = await renderToString(h(Component, {
    content: { text: 'Power $x^2$ and invalid $\\notARealCommand{$' },
    imageUrls: {},
  }))
  assert.match(html, /class="katex"/)
  assert.match(html, /msupsub/)
  assert.match(html, /\\notARealCommand/)
})

after(async () => { await vite?.close() })
