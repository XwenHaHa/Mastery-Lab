import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
let vite

test('unsafe API requests attach the in-memory CSRF token and same-origin cookies', async () => {
  let captured
  globalThis.fetch = async (_url, options) => {
    captured = options
    return { ok: true, status: 200, text: async () => JSON.stringify({ code: 0, message: 'ok', data: null }) }
  }

  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const client = await vite.ssrLoadModule('/src/api/client.ts')
  client.setCsrfToken('csrf-one-time-token')
  await client.request('/courses', { method: 'POST', body: '{}' })

  assert.equal(captured.credentials, 'same-origin')
  assert.equal(captured.headers['X-CSRF-Token'], 'csrf-one-time-token')
  assert.equal(client.getCsrfHeaders()['X-CSRF-Token'], 'csrf-one-time-token')
})

after(async () => {
  await vite?.close()
  delete globalThis.fetch
})
