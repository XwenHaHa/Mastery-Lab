import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const root = fileURLToPath(new URL('../', import.meta.url))
test('PPTX is a supported course source and import preview exposes slide navigation and notes', async () => {
  const { sourceTypeLabel, validateCourseFile } = await import('vite').then(async ({ createServer }) => {
    const vite = await createServer({ root: fileURLToPath(new URL('../../', import.meta.url)), server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' })
    try { return await vite.ssrLoadModule('/src/utils/sourceTypes.ts') } finally { await vite.close() }
  })
  assert.equal(sourceTypeLabel('pptx'), 'PPTX')
  assert.equal(validateCourseFile({ name: 'lesson.PPTX', size: 20 }), '')
  assert.match(validateCourseFile({ name: 'legacy.ppt', size: 20 }), /不支持/)
  const importView = await readFile(new URL('../views/CourseImportView.vue', import.meta.url), 'utf8')
  assert.match(importView, /\.pptx/)
  assert.match(importView, /PPTX/)
  assert.match(importView, /PPTX/)
  const preview = await readFile(new URL('../components/SourceDocumentPreview.vue', import.meta.url), 'utf8')
  assert.match(preview, /幻灯片列表/)
  assert.match(preview, /PptxSlidePreview/)
  const slide = await readFile(new URL('../components/PptxSlidePreview.vue', import.meta.url), 'utf8')
  assert.match(slide, /演讲者备注/)
  assert.match(slide, /speaker_notes/)
  assert.match(slide, /tables/)
})


