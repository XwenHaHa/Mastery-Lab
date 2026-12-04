import assert from 'node:assert/strict'
import { test, after } from 'node:test'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'

let vite
async function layout(width = 1440) {
  vite ??= await createServer({ root: fileURLToPath(new URL('../../', import.meta.url)), server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { useClassroomLayout } = await vite.ssrLoadModule('/src/composables/useClassroomLayout.ts')
  return useClassroomLayout(width)
}
after(async () => { await vite?.close() })
const visible = state => ['catalogVisible', 'infoVisible', 'sourceVisible', 'composerVisible'].map(key => state[key].value)

test('desktop defaults and independent panel toggles', async () => {
  const state = await layout()
  assert.deepEqual(visible(state), [true, true, false, true])
  state.catalogOpen.value = false
  state.setComposerOpen(false)
  assert.deepEqual(visible(state), [false, true, false, false])
  state.sourceOpen.value = true
  state.infoOpen.value = false
  assert.deepEqual(visible(state), [false, false, true, false])
})

test('narrow screens start without side panels', async () => {
  assert.deepEqual(visible(await layout(800)), [false, false, false, true])
  assert.deepEqual(visible(await layout(1100)), [true, false, false, true])
})

test('focus hides all panels without overwriting normal preferences', async () => {
  const state = await layout()
  state.sourceOpen.value = true
  state.toggleFocus()
  assert.equal(state.focusMode.value, true)
  assert.deepEqual(visible(state), [false, false, false, false])
  assert.equal(state.catalogOpen.value, true)
  assert.equal(state.infoOpen.value, true)
  assert.equal(state.sourceOpen.value, true)
  assert.equal(state.composerOpen.value, true)
  state.toggleFocus()
  assert.deepEqual(visible(state), [true, true, true, true])
})

test('temporary focus composer does not change a previously collapsed normal composer', async () => {
  const state = await layout()
  state.catalogOpen.value = false
  state.infoOpen.value = false
  state.setComposerOpen(false)
  for (let cycle = 0; cycle < 3; cycle++) {
    state.toggleFocus()
    assert.deepEqual(visible(state), [false, false, false, false])
    state.setComposerOpen(true)
    assert.deepEqual(visible(state), [false, false, false, true])
    assert.equal(state.focusMode.value, true)
    state.toggleFocus()
    assert.deepEqual(visible(state), [false, false, false, false])
  }
})

test('closing the temporary composer restores an open normal composer on exit', async () => {
  const state = await layout()
  state.toggleFocus()
  state.setComposerOpen(true)
  state.setComposerOpen(false)
  state.toggleFocus()
  assert.equal(state.composerVisible.value, true)
})

test('layout state is per classroom instance, with no persistent or shared state', async () => {
  const first = await layout()
  first.catalogOpen.value = false
  first.toggleFocus()
  const second = await layout()
  assert.equal(second.focusMode.value, false)
  assert.deepEqual(visible(second), [true, true, false, true])
})
