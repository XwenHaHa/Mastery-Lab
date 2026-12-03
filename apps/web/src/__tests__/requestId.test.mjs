import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { after, afterEach, test } from 'node:test'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../../', import.meta.url))
const originalCrypto = Object.getOwnPropertyDescriptor(globalThis, 'crypto')
const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
let vite
async function helper() {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  return (await vite.ssrLoadModule('/src/utils/requestId.ts')).createRequestId
}
function useCrypto(value) {
  Object.defineProperty(globalThis, 'crypto', { configurable: true, value })
}
afterEach(() => {
  if (originalCrypto) Object.defineProperty(globalThis, 'crypto', originalCrypto)
  else delete globalThis.crypto
})
after(async () => { await vite?.close() })

test('request IDs prefer the native UUID method with its Crypto receiver', async () => {
  const createRequestId = await helper()
  const native = {
    randomUUID() { assert.equal(this, native); return 'a5822782-09ef-42a3-b1c7-0dfab8c3d2b3' },
    getRandomValues() { assert.fail('native UUID should not need the fallback') },
  }
  useCrypto(native)
  assert.equal(createRequestId(), 'a5822782-09ef-42a3-b1c7-0dfab8c3d2b3')
})

test('plain HTTP without randomUUID generates a valid v4 UUID from getRandomValues', async () => {
  const createRequestId = await helper()
  const insecure = {
    getRandomValues(bytes) {
      assert.equal(this, insecure)
      assert.ok(bytes instanceof Uint8Array)
      assert.equal(bytes.length, 16)
      bytes.set(Array.from({ length: 16 }, (_, i) => i))
      return bytes
    },
  }
  useCrypto(insecure)
  assert.equal(createRequestId(), '00010203-0405-4607-8809-0a0b0c0d0e0f')
})

test('HTTP fallback IDs have correct version/variant bits and do not repeat', async () => {
  const createRequestId = await helper()
  useCrypto({ getRandomValues: webcrypto.getRandomValues.bind(webcrypto) })
  const ids = Array.from({ length: 2000 }, createRequestId)
  assert.ok(ids.every(id => uuidV4.test(id)))
  assert.equal(new Set(ids).size, ids.length)
})

test('missing secure entropy fails explicitly instead of using timestamps or Math.random', async () => {
  const createRequestId = await helper()
  for (const crypto of [undefined, {}]) {
    useCrypto(crypto)
    assert.throws(() => createRequestId(), /安全随机数/)
  }
})

test('entropy failure propagates to the classroom error boundary', async () => {
  const createRequestId = await helper()
  useCrypto({ getRandomValues() { throw new Error('synthetic entropy failure') } })
  assert.throws(() => createRequestId(), /synthetic entropy failure/)
})
