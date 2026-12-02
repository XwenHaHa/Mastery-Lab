import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { test, after } from 'node:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

// No backend or dependency additions. Vite loads the real TypeScript/Vue modules in memory.
const root = fileURLToPath(new URL('../../', import.meta.url))
async function helper(name) {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  return vite.ssrLoadModule(`/src/utils/${name}.ts`)
}
const block = (id, text = id, extra = {}) => ({
  id, content_type: 'paragraph', content: { text, runs: [{ text }] }, hierarchy: [],
  order_index: 0, source_location: { part: 'word/document.xml', paragraph_index: 1 }, material_refs: [], metadata: {}, ...extra,
})
const page = (name, blocks = []) => ({ available: true, documentId: name, sourceName: `${name}.docx`, sourceType: 'docx', total: blocks.length, offset: 0, limit: 100, blocks, warnings: [] })
const deferred = () => { let resolve, reject; const promise = new Promise((ok, fail) => { resolve = ok; reject = fail }); return { promise, resolve, reject } }

// An assertion against the current UI makes the initial red visible without a server.
test('import advertises DOCX and accepts .docx without admitting .doc/.docm', async () => {
  const view = await readFile(new URL('../views/CourseImportView.vue', import.meta.url), 'utf8')
  assert.match(view, /DOCX/)
  assert.match(view, /accept="[^"]*\.docx/)
  assert.doesNotMatch(view, /accept="[^"]*\.doc(?:,|")/)
})

test('one format helper covers DOCX, Markdown, PDF and unknown sources', async () => {
  const { sourceTypeLabel, validateCourseFile } = await helper('sourceTypes')
  assert.equal(sourceTypeLabel('docx'), 'DOCX')
  assert.equal(sourceTypeLabel('docx', true), 'DOCX')
  assert.equal(sourceTypeLabel('markdown'), 'Markdown')
  assert.equal(sourceTypeLabel('markdown', true), 'MD')
  assert.equal(sourceTypeLabel('pdf'), 'PDF')
  assert.equal(sourceTypeLabel('future'), '未知格式')
  for (const name of ['book.docx', 'BOOK.DOCX', 'book.md', 'book.pdf']) assert.equal(validateCourseFile({ name, size: 1 }), '')
  for (const name of ['book.doc', 'book.docm', 'book.docx.exe']) assert.match(validateCourseFile({ name, size: 1 }), /不支持/)
  assert.match(validateCourseFile({ name: 'book.docx', size: 0 }), /空/)
  assert.equal(validateCourseFile({ name: 'book.docx', size: 20 * 1024 ** 2 }), '')
  assert.match(validateCourseFile({ name: 'book.docx', size: 20 * 1024 ** 2 + 1 }), /20/)
})

test('all former PDF-or-Markdown labels use the common helper', async () => {
  for (const name of ['CoursesView', 'CourseDetailView', 'CourseImportView']) {
    const view = await readFile(new URL(`../views/${name}.vue`, import.meta.url), 'utf8')
    assert.match(view, /sourceTypeLabel\(/)
    assert.doesNotMatch(view, /sourceType\s*===\s*'pdf'\s*\?/)
  }
})

test('source links allow only explicit http(s)/mailto, never relative or disguised URLs', async () => {
  const { safeSourceHref } = await helper('sourceDocument')
  for (const url of ['https://example.com/x?q=1', 'http://example.com', 'mailto:a@example.com']) assert.equal(safeSourceHref(url), url)
  for (const url of ['javascript:alert(1)', 'data:text/html,hi', 'file:///C:/secret', '//example.com', '/api/v1/health', 'java\nscript:x', ' https://example.com', 'https://user:password@example.com', 'https:\\example.com', '', null]) assert.equal(safeSourceHref(url), '')
})

test('pagination sends camelCase pointId, defaults to 100 and caps at 200', async () => {
  const { sourceDocumentQuery } = await helper('sourceDocument')
  assert.equal(sourceDocumentQuery({}), '?offset=0&limit=100')
  assert.equal(sourceDocumentQuery({ pointId: 7, offset: 100, limit: 100 }), '?pointId=7&offset=100&limit=100')
  assert.equal(sourceDocumentQuery({ offset: -1, limit: 999 }), '?offset=0&limit=200')
  assert.equal(sourceDocumentQuery({ offset: NaN, limit: NaN }), '?offset=0&limit=100')
})

test('material references are deduplicated recursively, not resolved from image_key or URLs', async () => {
  const { collectSourceMaterialIds } = await helper('sourceDocument')
  const nested = block('table', '', { content_type: 'table', material_refs: [2, -1, 'https://evil.test/x'], content: { rows: 1, columns: 1, cells: [{ row: 1, column: 1, row_span: 1, col_span: 1, blocks: [block('p', '', { content: { runs: [{ text: '', material_id: 5 }, { text: '', image_key: 'https://evil.test/img' }, { text: '', material_id: 2 }] } })] }] } })
  assert.deepEqual(collectSourceMaterialIds([nested]), [2, 5])
})

test('table rows preserve 1-based cell coordinates and spans without duplicating covered cells', async () => {
  const { sourceTableRows } = await helper('sourceDocument')
  const cells = [
    { row: 1, column: 1, row_span: 2, col_span: 2, blocks: [block('merged')] },
    { row: 2, column: 3, row_span: 1, col_span: 1, blocks: [block('tail')] },
    { row: 1, column: 3, row_span: 1, col_span: 1, blocks: [block('head')] },
  ]
  const frozen = JSON.stringify(cells)
  const rows = sourceTableRows({ rows: 2, columns: 3, cells })
  assert.deepEqual(rows.map(row => row.map(cell => cell.blocks[0].id)), [['merged', 'head'], ['tail']])
  assert.equal(rows[0][0].row_span, 2)
  assert.equal(rows[0][0].col_span, 2)
  assert.equal(JSON.stringify(cells), frozen)
})

test('list grouping nests levels, preserves source numbering and never mutates the source', async () => {
  const { groupSourceBlocks, sourceLocationLabel } = await helper('sourceDocument')
  const item = (id, ordered, level, number) => block(id, id, { content_type: 'list_item', metadata: { list: { ordered, level, number } } })
  const blocks = [block('intro'), item('a', true, 0, 4), item('nested', false, 1), item('b', true, 0, 5), block('end')]
  const before = JSON.stringify(blocks)
  const groups = groupSourceBlocks(blocks)
  assert.equal(groups[1].kind, 'list')
  assert.equal(groups[1].items.length, 2)
  assert.equal(groups[1].items[0].block.metadata.list.number, 4)
  assert.equal(groups[1].items[0].children[0].ordered, false)
  assert.equal(JSON.stringify(blocks), before)
  assert.match(sourceLocationLabel({ part: 'word/document.xml', paragraph_index: 9 }), /段落 9/)
  assert.match(sourceLocationLabel({ part: 'word/document.xml', table_index: 3, row: 2, column: 1 }), /表格 3/)
})

test('latest source load wins even if a transport ignores abort; unmount cancels results', async () => {
  const { createSourcePreviewLoader } = await helper('sourcePreviewLoader')
  const a = deferred(), b = deferred(), calls = []
  const loader = createSourcePreviewLoader({
    document: (courseId, query, signal) => { calls.push({ courseId, query, signal }); return calls.length === 1 ? a.promise : b.promise },
    material: async () => { throw new Error('not needed') },
  })
  const first = loader.load(1, { pointId: 10, offset: 100 })
  const second = loader.load(1, { pointId: 11, offset: 0 })
  assert.equal(calls[0].signal.aborted, true)
  b.resolve(page('current'))
  assert.equal((await second).document.documentId, 'current')
  a.resolve(page('stale'))
  assert.equal(await first, null)
  const c = deferred()
  const disposed = createSourcePreviewLoader({ document: () => c.promise, material: async () => null })
  const pending = disposed.load(2, {})
  disposed.dispose()
  c.resolve(page('unmounted'))
  assert.equal(await pending, null)
})

test('stale failures are ignored, active errors surface and missing materials are explicit', async () => {
  const { createSourcePreviewLoader } = await helper('sourcePreviewLoader')
  const a = deferred(), b = deferred(); let count = 0
  const loader = createSourcePreviewLoader({ document: () => (++count === 1 ? a.promise : b.promise), material: async () => null })
  const first = loader.load(1, {}), second = loader.load(1, {})
  a.reject(new Error('stale network error'))
  assert.equal(await first, null)
  b.reject(new Error('active network error'))
  await assert.rejects(second, /active network error/)
  const missing = createSourcePreviewLoader({ document: async () => page('missing', [block('p', '', { material_refs: [9] })]), material: async () => { throw new Error('404') } })
  assert.deepEqual((await missing.load(1, {})).materials, [])
})

let vite
async function component(name) {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  return (await vite.ssrLoadModule(`/src/components/${name}.vue`)).default
}
after(async () => { await vite?.close() })

test('structured renderer escapes text, retains inline image order and safe link/format nodes', async () => {
  const Component = await component('SourceDocumentBlocks')
  const runs = [
    { text: '<script>unsafe()</script>', bold: true }, { text: 'italic', italic: true, underline: true },
    { text: 'before' }, { text: 'diagram', material_id: 7, image_key: 'image1' }, { text: 'after' },
    { text: 'unsafe-link', href: 'javascript:alert(1)' }, { text: 'safe-link', href: 'https://example.com' },
    { text: 'external-image', image_key: 'https://evil.test/image.png' },
  ]
  const url = '/api/v1/courses/1/materials/7/content'
  const html = await renderToString(h(Component, { blocks: [block('inline', '', { content: { text: '', runs } })], imageUrls: { 7: url } }))
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(html, /<script|javascript:|src="https:\/\/evil/)
  assert.match(html, /<strong/); assert.match(html, /<em/); assert.match(html, /<u/)
  assert.ok(html.indexOf('before') < html.indexOf('<img') && html.indexOf('<img') < html.indexOf('after'))
  assert.match(html, /href="https:\/\/example.com"/)
  assert.match(html, /noopener noreferrer/)
  assert.match(html, /图片缺失/)
})

test('structured renderer uses heading hierarchy, semantic lists and recursive merged tables', async () => {
  const Component = await component('SourceDocumentBlocks')
  const child = block('nested-cell', 'nested text')
  const nested = block('nested-table', '', { content_type: 'table', content: { rows: 1, columns: 1, cells: [{ row: 1, column: 1, row_span: 1, col_span: 1, blocks: [child] }] } })
  const blocks = [
    block('h', 'heading six', { content_type: 'heading', metadata: { heading_level: 6 }, hierarchy: [{ title: 'ancestor', level: 1 }] }),
    block('li', 'numbered', { content_type: 'list_item', metadata: { list: { ordered: true, level: 0, number: 4, marker: '4.' } } }),
    block('subli', 'bullet', { content_type: 'list_item', metadata: { list: { ordered: false, level: 1 } } }),
    block('t', '', { content_type: 'table', source_location: { part: 'word/document.xml', table_index: 1 }, content: { rows: 2, columns: 2, cells: [{ row: 1, column: 1, row_span: 2, col_span: 2, blocks: [nested] }] } }),
  ]
  const before = JSON.stringify(blocks)
  const html = await renderToString(h(Component, { blocks, imageUrls: {} }))
  assert.match(html, /<h6/); assert.match(html, /ancestor/)
  assert.match(html, /<ol/); assert.match(html, /<ul/); assert.match(html, /value="4"/)
  assert.match(html, /rowspan="2"/); assert.match(html, /colspan="2"/)
  assert.equal((html.match(/<table/g) ?? []).length, 2)
  assert.match(html, /nested text/)
  assert.equal(JSON.stringify(blocks), before)
})

test('source preview is wired into import and per-point detail, separate from mutable text', async () => {
  for (const name of ['CourseImportView', 'CourseDetailView']) {
    const text = await readFile(new URL(`../views/${name}.vue`, import.meta.url), 'utf8')
    assert.match(text, /<SourceDocumentPreview/)
    if (name === 'CourseDetailView') assert.match(text, /:point-id="selectedPointId"/)
  }
  const preview = await readFile(new URL('../components/SourceDocumentPreview.vue', import.meta.url), 'utf8')
  assert.doesNotMatch(preview, /v-html/)
  assert.match(preview, /onBeforeUnmount/)
})



test('images require matching course/id, raster image MIME and the exact material content URL', async () => {
  const { sourceImageUrl } = await helper('sourceDocument')
  const asset = { id: 7, courseId: 1, kind: 'image', mimeType: 'image/png', url: '/api/v1/courses/1/materials/7/content' }
  assert.equal(sourceImageUrl(asset, 1), asset.url)
  for (const patch of [
    { courseId: 2 }, { id: 8 }, { mimeType: 'image/svg+xml' }, { kind: 'video' },
    { url: 'https://evil.test/pixel.png' }, { url: '/api/v1/courses/2/materials/7/content' },
    { url: '/api/v1/courses/1/materials/7/content?token=leak' }, { url: 'data:image/png;base64,AAAA' },
  ]) assert.equal(sourceImageUrl({ ...asset, ...patch }, 1), '')
})

test('API source-document method sends exact course, point, bounds and abort signal', async () => {
  vite ??= await createServer({ root, server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
  const { courseApi } = await vite.ssrLoadModule('/src/api/index.ts')
  const controller = new AbortController()
  const previous = globalThis.fetch
  let captured
  globalThis.fetch = async (url, init) => {
    captured = { url, init }
    return new Response(JSON.stringify({ code: 0, message: 'ok', data: page('api') }))
  }
  try {
    const result = await courseApi.sourceDocument(42, { pointId: 9, offset: 100, limit: 999 }, controller.signal)
    assert.equal(captured.url, '/api/v1/courses/42/source-document?pointId=9&offset=100&limit=200')
    assert.equal(captured.init.signal, controller.signal)
    assert.equal(result.sourceType, 'docx')
  } finally { globalThis.fetch = previous }
})

test('mounted preview resets pagination on point/course changes and clears stale DOM', async () => {
  const { createRenderer, nextTick, defineComponent } = await import('vue')
  // Compile the actual client SFC (SSR-only modules cannot be mounted in a renderer).
  const { parse, compileScript } = await import('vue/compiler-sfc')
  const { default: ts } = await import('typescript')
  const source = await readFile(new URL('../components/SourceDocumentPreview.vue', import.meta.url), 'utf8')
  const { descriptor } = parse(source)
  const compiled = compileScript(descriptor, { id: 'source-preview-test', inlineTemplate: true })
  const modules = {
    vue: await import('vue'),
    '@/api': await vite.ssrLoadModule('/src/api/index.ts'),
    '@/api/client': await vite.ssrLoadModule('/src/api/client.ts'),
    '@/utils/sourceTypes': await helper('sourceTypes'),
    '@/utils/sourceDocument': await helper('sourceDocument'),
    '@/utils/sourcePreviewLoader': await helper('sourcePreviewLoader'),
    './SourceDocumentBlocks.vue': { default: defineComponent({ props: ['blocks'], setup: props => () => h('snapshot', {}, props.blocks.map(b => b.id).join(' ')) }) },
    './PptxSlidePreview.vue': { default: defineComponent({ props: ['block'], setup: props => () => h('pptx-slide', {}, props.block?.id ?? '') }) },
    './DiagramStudyPanel.vue': { default: defineComponent({ props: ['courseId', 'diagrams'], setup: () => () => h('diagram-study') }) },
  }
  const js = ts.transpileModule(compiled.content, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText
  const exports = {}
  new Function('require', 'exports', js)(name => { assert.ok(modules[name], name); return modules[name] }, exports)
  const Component = exports.default
  const node = (type, text = '') => ({ type, text, props: {}, children: [], parent: null })
  const renderer = createRenderer({
    createElement: type => node(type), createText: text => node('#text', text), createComment: text => node('#comment', text),
    setText: (n, text) => { n.text = text }, setElementText: (n, text) => { n.text = text; n.children = [] },
    patchProp: (n, key, old, value) => { n.props[key] = value },
    insert: (n, parent, anchor) => { if (n.parent) n.parent.children.splice(n.parent.children.indexOf(n), 1); n.parent = parent; const at = parent.children.indexOf(anchor); parent.children.splice(at < 0 ? parent.children.length : at, 0, n) },
    remove: n => { if (n.parent) { n.parent.children.splice(n.parent.children.indexOf(n), 1); n.parent = null } },
    parentNode: n => n.parent, nextSibling: n => n.parent?.children[n.parent.children.indexOf(n) + 1] ?? null,
  })
  const container = node('root')
  const find = (n, predicate) => predicate(n) ? n : n.children.map(child => find(child, predicate)).find(Boolean)
  const content = n => n.type === '#comment' ? '' : n.text + n.children.map(content).join('')
  const calls = [], waiting = []
  const previous = globalThis.fetch
  globalThis.fetch = (url, init) => {
    const request = deferred(); calls.push({ url, signal: init.signal }); waiting.push(request)
    return request.promise
  }
  const reply = (index, name, { available = true, total = 201, offset = 0 } = {}) => {
    const data = { ...page(name, [block(name)]), available, total, offset }
    waiting[index].resolve(new Response(JSON.stringify({ code: 0, message: 'ok', data })))
  }
  const settle = async () => { for (let i = 0; i < 8; i++) { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() } }
  const stub = name => defineComponent({ inheritAttrs: false, setup: (_, { attrs, slots }) => () => h(name, attrs, slots.default?.()) })
  const app = renderer.createApp({
    data: () => ({ courseId: 1, pointId: 10 }),
    render() { return h(Component, { courseId: this.courseId, pointId: this.pointId }) },
  })
  for (const name of ['el-button', 'el-alert', 'el-pagination']) app.component(name, stub(name))
  let mounted
  try {
    mounted = app.mount(container)
    await settle()
    assert.match(calls[0].url, /pointId=10&offset=0&limit=100/)
    reply(0, 'first-point'); await settle()
    assert.match(content(container), /first-point/)
    find(container, n => n.type === 'el-pagination').props['onUpdate:currentPage'](2)
    await settle()
    assert.match(calls[1].url, /pointId=10&offset=100&limit=100/)
    assert.doesNotMatch(content(container), /first-point/)
    mounted.pointId = 11; await settle()
    assert.equal(calls[1].signal.aborted, true)
    assert.match(calls[2].url, /pointId=11&offset=0&limit=100/)
    reply(2, 'second-point'); await settle()
    reply(1, 'stale-page', { offset: 100 }); await settle()
    assert.match(content(container), /second-point/)
    assert.doesNotMatch(content(container), /stale-page/)
    mounted.courseId = 2; await settle()
    assert.match(calls[3].url, /courses\/2\/source-document\?pointId=11&offset=0/)
    reply(3, 'old-course', { available: false, total: 0 }); await settle()
    assert.match(content(container), /没有结构化来源快照/)
    mounted.pointId = 12; await settle()
    app.unmount(); mounted = null
    assert.equal(calls[4].signal.aborted, true)
    reply(4, 'after-unmount'); await settle()
    assert.equal(container.children.length, 0)
  } finally { if (mounted) app.unmount(); globalThis.fetch = previous }
})


test('table coordinates fill omitted grid columns but never duplicate prior merged coverage', async () => {
  const { sourceTableRows } = await helper('sourceDocument')
  const merged = { row: 1, column: 2, row_span: 2, col_span: 2, blocks: [block('merged')] }
  const right = { row: 1, column: 4, row_span: 1, col_span: 1, blocks: [block('right')] }
  const underRight = { row: 2, column: 4, row_span: 1, col_span: 1, blocks: [block('under-right')] }
  const last = { row: 3, column: 3, row_span: 1, col_span: 1, blocks: [block('last')] }
  const content = { rows: 3, columns: 4, cells: [right, last, merged, underRight] }
  const before = JSON.stringify(content)
  const rows = sourceTableRows(content)
  assert.deepEqual(rows.map(row => row.map(cell => cell.column)), [[1, 2, 4], [1, 4], [1, 2, 3, 4]])
  assert.equal(rows[0][1], merged)
  assert.equal(rows[1][1], underRight)
  for (const cell of [rows[0][0], rows[1][0], rows[2][0], rows[2][1], rows[2][3]]) {
    assert.equal(cell.placeholder, true)
    assert.equal(cell.row_span, 1)
    assert.equal(cell.col_span, 1)
    assert.deepEqual(cell.blocks, [])
  }
  assert.equal(rows.flat().filter(cell => cell === merged).length, 1)
  assert.equal(JSON.stringify(content), before)
})

test('learning home links to import and course onboarding advertises supported DOCX', async () => {
  const dashboard = await readFile(new URL('../views/DashboardView.vue', import.meta.url), 'utf8')
  const courses = await readFile(new URL('../views/CoursesView.vue', import.meta.url), 'utf8')
  const importView = await readFile(new URL('../views/CourseImportView.vue', import.meta.url), 'utf8')
  assert.match(dashboard, /router\.push\(\{ name: 'course-import' \}\)/)
  assert.match(importView, /支持 Markdown、PDF、DOCX、PPTX/)
  assert.match(courses.split('\n').find(line => line.includes('导入一份')), /DOCX/)
  assert.match(courses.split('\n').find(line => line.includes('留空则按教材类型')), /DOCX/)
})


test('markdown renders inline and display formulae with KaTeX and preserves invalid input', async () => {
  const { renderMarkdown } = await helper('markdown')
  const html = renderMarkdown('Energy is $E=mc^2$.\n\n$$\\frac{a}{b}$$')
  assert.match(html, /class="katex"/)
  assert.match(html, /class="katex-display"/)
  assert.match(html, /msupsub/)
  const invalid = renderMarkdown('$$\\notARealCommand{$$')
  assert.match(invalid, /data-lang="math"/)
  assert.match(invalid, /\\notARealCommand/)
})
