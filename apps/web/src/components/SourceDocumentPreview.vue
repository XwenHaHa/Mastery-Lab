<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { courseApi, materialApi } from '@/api'
import { ApiError } from '@/api/client'
import type { DiagramPayload, SourceDocumentPage } from '@/api/types'
import { sourceTypeLabel } from '@/utils/sourceTypes'
import { safeSourceHref, sourceImageUrl } from '@/utils/sourceDocument'
import { createSourcePreviewLoader } from '@/utils/sourcePreviewLoader'
import SourceDocumentBlocks from './SourceDocumentBlocks.vue'
import PptxSlidePreview from './PptxSlidePreview.vue'
import DiagramStudyPanel from './DiagramStudyPanel.vue'

const props = defineProps<{ courseId: number; pointId?: number | null }>()
const PAGE_SIZE = 100
const currentPage = ref(1)
const selectedSlideId = ref('')
const document = shallowRef<SourceDocumentPage | null>(null)
const imageUrls = shallowRef<Readonly<Record<number, string>>>({})
const diagrams = shallowRef<readonly DiagramPayload[]>([])
const loading = ref(false)
const error = ref('')
const loader = createSourcePreviewLoader({ document: courseApi.sourceDocument, material: materialApi.get })
let viewGeneration = 0
const isPptx = computed(() => document.value?.sourceType === 'pptx')
const isPdf = computed(() => document.value?.sourceType === 'pdf')
const isWeb = computed(() => document.value?.sourceType === 'web')
const slideBlocks = computed(() => document.value?.blocks.filter(block => block.content_type === 'slide') ?? [])
const activeSlide = computed(() => slideBlocks.value.find(block => block.id === selectedSlideId.value) ?? slideBlocks.value[0] ?? null)
const range = computed(() => document.value?.blocks.length
  ? `${document.value.offset + 1}–${document.value.offset + document.value.blocks.length}` : '0')

async function loadPage(): Promise<void> {
  const generation = ++viewGeneration
  // Never leave a previous point/course snapshot on screen during a new request.
  document.value = null
  imageUrls.value = {}
  diagrams.value = []
  error.value = ''
  loading.value = true
  try {
    const result = await loader.load(props.courseId, { pointId: props.pointId, offset: (currentPage.value - 1) * PAGE_SIZE, limit: PAGE_SIZE })
    if (!result || generation !== viewGeneration) return
    document.value = result.document
    diagrams.value = result.document.diagrams ?? []
    selectedSlideId.value = result.document.blocks[0]?.id ?? ''
    imageUrls.value = Object.fromEntries(result.materials.map(asset => [asset.id, sourceImageUrl(asset, props.courseId)]))
    if (result.document.total > 0 && result.document.offset >= result.document.total) currentPage.value = Math.ceil(result.document.total / PAGE_SIZE)
  } catch (err) {
    if (generation === viewGeneration) error.value = err instanceof ApiError ? err.message : '加载源文档失败，请重试。'
  } finally {
    if (generation === viewGeneration) loading.value = false
  }
}

watch(() => [props.courseId, props.pointId, currentPage.value] as const, ([courseId, pointId, page], previous) => {
  if (previous && (courseId !== previous[0] || pointId !== previous[1]) && page !== 1) {
    currentPage.value = 1
    return
  }
  void loadPage()
}, { immediate: true })

onBeforeUnmount(() => { viewGeneration++; loader.dispose() })
</script>

<template>
  <section class="source-preview" aria-label="源文档预览" :aria-busy="loading" data-testid="source-document-preview">
    <header class="source-preview-head">
      <div>
        <h3>源文档预览 <span class="readonly-label">只读快照</span></h3>
        <p>保留导入时的来源结构。修改知识点名称、顺序或正文不会改变此快照。</p>
      </div>
      <el-button size="small" :disabled="loading" @click="loadPage">刷新来源</el-button>
    </header>
    <p class="source-limit-note">{{ isPdf ? 'PDF preview shows extracted pages and parse quality; it is not a facsimile. Verify formulas and figures against the source PDF.' : 'Structured preview only; images are displayed as assets and are not interpreted.' }}</p>
    <p v-if="loading" class="source-state" role="status">正在加载源文档…</p>
    <div v-else-if="error" class="source-error" role="alert">
      <el-alert :title="error" type="error" :closable="false" show-icon />
      <el-button size="small" @click="loadPage">重试</el-button>
    </div>
    <template v-else-if="document">
      <p class="source-summary">{{ document.sourceName }} · {{ sourceTypeLabel(document.sourceType) }}</p>
      <dl v-if="isWeb" class="web-source-meta">
        <dt>原始 URL</dt><dd><a :href="safeSourceHref(document.originalUrl) || undefined" target="_blank" rel="noopener noreferrer">{{ document.originalUrl }}</a></dd>
        <dt>最终 URL</dt><dd><a :href="safeSourceHref(document.finalUrl) || undefined" target="_blank" rel="noopener noreferrer">{{ document.finalUrl }}</a></dd>
        <dt>抓取时间</dt><dd>{{ document.fetchedAt }}</dd>
      </dl>
      <details v-if="document.warnings.length" class="source-warnings" open>
        <summary>解析提醒（{{ document.warnings.length }}）</summary>
        <ul><li v-for="(warning, index) in document.warnings" :key="index">{{ warning }}</li></ul>
      </details>
      <p v-if="!document.available" class="source-state" data-testid="source-unavailable">此课程没有结构化来源快照（旧课程或不支持来源预览的格式），原有知识点正文仍可正常阅读。</p>
      <template v-else>
        <DiagramStudyPanel :course-id="courseId" :diagrams="diagrams" />
        <p v-if="!document.blocks.length" class="source-state">{{ pointId ? '此知识点没有关联的来源块，可能是手工新增的知识点。' : '此文档没有可展示的来源块。' }}</p>
        <div v-else-if="isPptx" class="pptx-preview" data-testid="pptx-slide-preview">
          <nav class="slide-nav" aria-label="幻灯片列表">
            <button v-for="block in slideBlocks" :key="block.id" type="button" :aria-current="activeSlide?.id === block.id ? 'page' : undefined"
              :class="{ active: activeSlide?.id === block.id }" @click="selectedSlideId = block.id">
              <span>{{ block.metadata.slide_number ?? block.content.slide_number }}</span>
              <strong>{{ block.content.title || `第 ${block.content.slide_number} 张幻灯片` }}</strong>
            </button>
          </nav>
          <PptxSlidePreview v-if="activeSlide" :block="activeSlide" :image-urls="imageUrls" />
        </div>
        <SourceDocumentBlocks v-else :blocks="document.blocks" :image-urls="imageUrls" />
        <footer class="source-pagination">
          <span>来源块 {{ range }} / {{ document.total }}{{ pointId ? '（当前知识点）' : '' }}</span>
          <el-pagination v-if="document.total > PAGE_SIZE" v-model:current-page="currentPage" :page-size="PAGE_SIZE" :total="document.total"
            layout="prev, pager, next" small aria-label="源文档分页" />
        </footer>
      </template>
    </template>
  </section>
</template>

<style scoped>
.web-source-meta { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 6px 10px; font-size: 12px; }
.web-source-meta dt { color: var(--ml-text-3); }
.web-source-meta dd { margin: 0; overflow-wrap: anywhere; }
.web-source-meta a { color: var(--ml-accent); }
.pptx-preview { display: grid; grid-template-columns: minmax(150px, 220px) minmax(0, 1fr); gap: 16px; margin-top: 14px; }
.slide-nav { display: grid; align-content: start; gap: 6px; max-height: 520px; overflow: auto; }
.slide-nav button { display: grid; gap: 4px; grid-template-columns: 28px minmax(0, 1fr); text-align: left; padding: 8px; border: 1px solid var(--ml-border); border-radius: 6px; background: transparent; color: var(--ml-text-2); cursor: pointer; }
.slide-nav button.active { border-color: var(--el-color-primary); background: var(--ml-surface); }
.slide-nav span { color: var(--ml-text-3); }
.slide-nav strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; font-weight: 500; }
@media (max-width: 760px) { .web-source-meta { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 6px 10px; font-size: 12px; }
.web-source-meta dt { color: var(--ml-text-3); }
.web-source-meta dd { margin: 0; overflow-wrap: anywhere; }
.web-source-meta a { color: var(--ml-accent); }
.pptx-preview { grid-template-columns: 1fr; } .slide-nav { display: flex; max-height: none; overflow-x: auto; } .slide-nav button { min-width: 150px; } }
.source-preview { min-width: 0; padding: 18px 0; border-top: 1px solid var(--ml-border); margin-top: 20px; }
.source-preview-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.source-preview-head h3 { font-size: 15px; font-weight: 600; margin: 0; color: var(--ml-text); }
.source-preview-head p, .source-limit-note, .source-summary { margin: 6px 0 0; color: var(--ml-text-3); font-size: 12px; line-height: 1.7; }
.readonly-label { font-size: 11px; font-weight: 400; color: var(--ml-text-3); margin-left: 8px; }
.source-summary { color: var(--ml-text-2); overflow-wrap: anywhere; margin-top: 14px; }
.source-state { padding: 22px 0; color: var(--ml-text-3); font-size: 13px; line-height: 1.8; }
.source-error { display: grid; justify-items: start; gap: 10px; margin-top: 16px; }
.source-warnings { margin: 14px 0; font-size: 12px; color: var(--ml-text-2); border-left: 2px solid var(--el-color-warning); padding-left: 12px; }
.source-warnings summary { cursor: pointer; }
.source-warnings ul { padding-left: 18px; line-height: 1.8; max-height: 180px; overflow: auto; }
.source-pagination { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; border-top: 1px solid var(--ml-border); margin-top: 16px; padding-top: 12px; color: var(--ml-text-3); font-size: 12px; }
</style>
