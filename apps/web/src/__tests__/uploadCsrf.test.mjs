import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
let vite

/** 回归测试：教材上传用原生 XHR，必须像 request() 一样带上 X-CSRF-Token，否则后端返回 4030「CSRF 校验失败」。 */
test('course material upload sends the in-memory CSRF token through XHR', async () => {
  const captured = []
  globalThis.XMLHttpRequest = class {
    constructor() {
      this.upload = {}
      this.headers = {}
      this.status = 200
      this.responseText = JSON.stringify({ code: 0, message: 'ok', data: { id: 7 } })
      captured.push(this)
    }

    open(method, url) {
      this.method = method
      this.url = url
    }

    setRequestHeader(name, value) {
      this.headers[name] = value
    }

    send() {
      this.onload?.()
    }
  }

  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const client = await vite.ssrLoadModule('/src/api/client.ts')
  client.setCsrfToken('csrf-upload-token')
  const api = await vite.ssrLoadModule('/src/api/index.ts')

  const file = new File(['%PDF-1.4 test'], 'guide.pdf', { type: 'application/pdf' })
  const result = await api.uploadCourseMaterial(file)

  assert.equal(captured.length, 1)
  assert.equal(captured[0].method, 'POST')
  assert.match(captured[0].url, /\/courses\/upload$/)
  assert.equal(captured[0].headers['X-CSRF-Token'], 'csrf-upload-token')
  assert.equal(result.id, 7)
})

after(async () => {
  await vite?.close()
  delete globalThis.XMLHttpRequest
})
