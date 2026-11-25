import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import test from 'node:test'
import { pathToFileURL } from 'node:url'
const require = createRequire(resolve('apps/web/package.json'))
const ts = require('typescript')
function moduleUrl(path, replacements = {}) {
  let source = readFileSync(path, 'utf8')
  for (const [from,to] of Object.entries(replacements)) source = source.replaceAll(from,to)
  return `data:text/javascript;base64,${Buffer.from(ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.ESNext, target:ts.ScriptTarget.ES2022}}).outputText).toString('base64')}`
}
const client = moduleUrl('apps/web/src/api/client.ts', {'import.meta.env.VITE_API_BASE': "'/api/v1'"})
const {materialApi} = await import(moduleUrl('apps/web/src/api/index.ts', {"'./client'":JSON.stringify(client)}))
const {safeMaterialUrl, materialReference, materialMarkdown} = await import(moduleUrl('apps/web/src/utils/materials.ts', {"'@/api/client'":JSON.stringify(client)}))
test('material GET and DELETE use required course ownership routes', async () => {
  const calls=[]
  globalThis.fetch=async (url, init) => { calls.push([url, init.method ?? 'GET']); return new Response(JSON.stringify({code:0,data:null})) }
  await materialApi.get(7, 12)
  await materialApi.remove(7, 12)
  assert.deepEqual(calls, [['/api/v1/courses/7/materials/12','GET'], ['/api/v1/courses/7/materials/12','DELETE']])
})
test('only exact course-scoped, verified server URLs accepted', () => {
  const good='/api/v1/courses/7/materials/12/content'
  assert.equal(safeMaterialUrl(good,7,12),good)
  for (const url of ['',null,'https://evil.invalid'+good,'//evil.invalid'+good,'javascript:alert(1)',
    '/api/v1/materials/12/content', '/api/v1/courses/8/materials/12/content', good+'?redirect=https://evil.invalid',
    '/api/v1/courses/7/materials/11/../12/content',good+'#hash','data:image/svg+xml,x']) {
    assert.equal(safeMaterialUrl(url,7,12),'',String(url))
  }
})
test('material references are IDs and captions cannot inject Markdown', () => {
  assert.equal(materialReference('material://12'),12)
  assert.equal(materialReference('https://evil.invalid'),null)
  assert.equal(materialReference('material://0'),null)
  const value=materialMarkdown(12,'x](https://evil.invalid)\n<img>', 'image')
  assert.ok(!value.includes('x](https'))
  assert.ok(value.endsWith('(material://12)'))
})

const highlight = moduleUrl('apps/web/src/utils/highlight.ts')
const {renderMarkdown} = await import(moduleUrl('apps/web/src/utils/markdown.ts', {
  "'./highlight'": JSON.stringify(highlight), "'katex'": JSON.stringify(pathToFileURL(require.resolve('katex')).href),
}))
test('caption containing Markdown cannot create an arbitrary link in actual renderer', () => {
  const caption = 'x](https://evil.invalid) ![track](https://evil.invalid/track)'
  const html = renderMarkdown(materialMarkdown(12,caption,'image'))
  assert.ok(!html.includes('href="https://evil.invalid'),html)
  assert.ok(!html.includes('src="https://evil.invalid'),html)
})
test('missing material reference is explicit, never an old unscoped URL', () => {
  const html = renderMarkdown('![removed](material://12)')
  assert.ok(html.includes('素材不可用'),html)
  assert.ok(html.includes('material://12'),html)
  assert.ok(!html.includes('<img'),html)
})
