<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { courseApi, materialApi } from '@/api'
import { ApiError } from '@/api/client'
import type { SourceDocumentPage } from '@/api/types'
import { sourceTypeLabel } from '@/utils/sourceTypes'
import { sourceImageUrl } from '@/utils/sourceDocument'
import { createSourcePreviewLoader } from '@/utils/sourcePreviewLoader'
import SourceDocumentBlocks from './SourceDocumentBlocks.vue'

const props = defineProps<{ courseId: number; pointId?: number | null }>()
const PAGE_SIZE = 100
const currentPage = ref(1)
const document = shallowRef<SourceDocumentPage | null>(null)
const imageUrls = shallowRef<Readonly<Record<number, string>>>({})
const loading = ref(false)
const error = ref('')
const loader = createSourcePreviewLoader({ document: courseApi.sourceDocument, material: materialApi.get })
let viewGeneration = 0
const range = computed(() => document.value?.blocks.length
  ? `${document.value.offset + 1}–${document.value.offset + document.value.blocks.length}` : '0')

async function loadPage(): Promise<void> {
  const generation = ++viewGeneration
  // Never leave a previous point/course snapshot on screen during a new request.
  document.value = null
  imageUrls.value = {}
  error.value = ''
  loading.value = true
  try {
    const result = await loader.load(props.courseId, { pointId: props.pointId, offset: (currentPage.value - 1) * PAGE_SIZE, limit: PAGE_SIZE })
    if (!result || generation !== viewGeneration) return
    document.value = result.document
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
    <p class="source-limit-note">这是结构化预览，不是 Word 分页或版式复刻；图片只作素材展示，未进行 OCR 或图像识别。</p>
    <p v-if="loading" class="source-state" role="status">正在加载源文档…</p>
    <div v-else-if="error" class="source-error" role="alert">
      <el-alert :title="error" type="error" :closable="false" show-icon />
      <el-button size="small" @click="loadPage">重试</el-button>
    </div>
    <template v-else-if="document">
      <p class="source-summary">{{ document.sourceName }} · {{ sourceTypeLabel(document.sourceType) }}</p>
      <details v-if="document.warnings.length" class="source-warnings" open>
        <summary>解析提醒（{{ document.warnings.length }}）</summary>
        <ul><li v-for="(warning, index) in document.warnings" :key="index">{{ warning }}</li></ul>
      </details>
      <p v-if="!document.available" class="source-state" data-testid="source-unavailable">此课程没有结构化来源快照（旧课程或非 DOCX 教材），原有知识点正文仍可正常阅读。</p>
      <template v-else>
        <p v-if="!document.blocks.length" class="source-state">{{ pointId ? '此知识点没有关联的来源块，可能是手工新增的知识点。' : '此文档没有可展示的来源块。' }}</p>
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
