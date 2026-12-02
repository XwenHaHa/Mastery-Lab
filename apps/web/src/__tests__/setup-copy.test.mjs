import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const setupViewPath = fileURLToPath(new URL('../views/SetupView.vue', import.meta.url))

test('setup page keeps readable Chinese copy', async () => {
  const source = await readFile(setupViewPath, 'utf8')

  assert.match(source, /创建管理员/)
  assert.match(source, /初始化令牌/)
  assert.match(source, /MASTERY_LAB_AUTH_SETUP_TOKEN/)
  assert.doesNotMatch(source, /\?{3,}/)
})