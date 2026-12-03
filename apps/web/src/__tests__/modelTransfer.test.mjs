import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let server, transfer
const entry = { name: '本地模型', baseUrl: 'http://127.0.0.1:11434/v1', modelName: 'demo', isDefault: false }
const file = (models, version = 1) => JSON.stringify({ version, models })

before(async () => {
  server = await createServer({ root: fileURLToPath(new URL('../../', import.meta.url)), server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  transfer = await server.ssrLoadModule('/src/utils/modelTransfer.ts')
})
after(async () => { await server?.close() })

test('round trip exports only portable fields, never secrets or test results', () => {
  const text = transfer.exportModels([{ ...entry, id: 2, apiKey: 'dummy-only', apiKeyCipher: 'cipher', apiKeyHint: 'hint', lastTestMessage: 'private' }])
  assert.deepEqual(JSON.parse(text), JSON.parse(file([entry])))
  assert.deepEqual(transfer.readModels('\uFEFF' + text), [entry])
})

test('rejects malformed, oversized, unsupported and secret-bearing files without echoing their contents', () => {
  for (const text of ['{', '[]', file([]), file([entry], 2), file([{ ...entry, apiKey: 'dummy-only' }]), file([{ ...entry, baseUrl: 'ftp://example.test' }]), file([{ ...entry, modelName: ' ' }]), file([{ ...entry, isDefault: 'true' }]), ' '.repeat(1024 * 1024 + 1)]) {
    assert.throws(() => transfer.readModels(text), error => !error.message.includes('dummy-only'))
  }
  for (const baseUrl of ['https://a:dummy-only@example.test/v1', 'https://example.test/v1?token=dummy-only', 'https://example.test/v1#dummy-only']) {
    assert.throws(() => transfer.exportModels([{ ...entry, baseUrl }]), error => !error.message.includes('dummy-only'))
  }
})

test('preview distinguishes existing names from duplicates within the file, without writing', () => {
  const entries = transfer.readModels(file([entry, { ...entry, name: ' 新增 ' }, { ...entry, name: '新增' }]))
  const rows = transfer.previewModels(entries, [entry])
  assert.deepEqual(rows.map(row => [row.name, row.state, row.key]), [[entry.name, 'existing', ''], ['新增', 'pending', ''], ['新增', 'duplicate', '']])
})

test('creates source default first on empty target and never asks to replace a target default', () => {
  const entries = [entry, { ...entry, name: '源默认', isDefault: true }]
  const rows = transfer.previewModels(entries, [])
  for (const row of rows) row.key = ' new-secret '
  assert.deepEqual(transfer.pendingModels(rows, true).map(row => row.name), ['源默认', entry.name])
  assert.deepEqual(transfer.pendingModels(rows, false).map(row => row.name), [entry.name, '源默认'])
  assert.deepEqual(transfer.createPayload(rows[1]), { ...entries[1], apiKey: 'new-secret', isDefault: false })
  rows[1].state = 'created'
  assert.deepEqual(transfer.pendingModels(rows, true).map(row => row.name), [entry.name])
})
