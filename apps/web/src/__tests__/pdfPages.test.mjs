import assert from 'node:assert/strict'
import { test, after } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'
let vite
async function helper() {
  vite ??= await createServer({ root: fileURLToPath(new URL('../../', import.meta.url)), server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  return vite.ssrLoadModule('/src/utils/pdfPages.ts')
}
after(async () => { await vite?.close() })
test('teaching navigation skips excluded points without dropping legacy points', async () => {
  const { teachingPoints } = await helper()
  assert.deepEqual(teachingPoints([{ id: 1 }, { id: 2, teachingEnabled: false }, { id: 3, teachingEnabled: true }]).map(p => p.id), [1, 3])
})
test('suggestions are editable copies, never a mutation or network write', async () => {
  const { suggestedPages } = await helper()
  const original = [{ pageNumber: 1, role: 'unknown', included: true, suggestedRole: 'cover', suggestedIncluded: false }]
  const proposed = suggestedPages(original)
  assert.equal(proposed[0].included, false)
  assert.equal(proposed[0].role, 'cover')
  assert.equal(original[0].included, true)
})
test('original page image resolves only an explicit source material reference', async () => {
  const { pageImageId } = await helper()
  assert.equal(pageImageId({ content: { runs: [{ text: 'page', material_id: 12 }] }, material_refs: [12] }), 12)
  assert.equal(pageImageId({ content: { runs: [{ image_key: 'https://evil.test/x' }] }, material_refs: [] }), null)
  assert.equal(pageImageId({ content: {}, material_refs: [-1, 'data:image/png;base64,x'] }), null)
})
