<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { courseApi, materialApi, pdfPageApi } from '@/api'
import { ApiError } from '@/api/client'
import type { ModelConfig, SourceDocumentPage, SourceVisionAnalysis } from '@/api/types'
import { createSourcePreviewLoader } from '@/utils/sourcePreviewLoader'
import { sourceImageUrl } from '@/utils/sourceDocument'
import { pageImageId } from '@/utils/pdfPages'

const props = defineProps<{ courseId: number; pointId?: number; pageNumber?: number; models?: ModelConfig[]; busy?: boolean }>()
const document = shallowRef<SourceDocumentPage | null>(null)
const imageUrl = ref('')
const loading = ref(false)
const error = ref('')
const imageFailed = ref(false)
const offset = ref(0)
const modelId = ref<number | null>(null)
const question = ref('')
const analyzing = ref(false)
const analysisError = ref('')
const analyses = ref<SourceVisionAnalysis[]>([])
const loader = createSourcePreviewLoader({ document: courseApi.sourceDocument, material: materialApi.get })
let generation = 0
const block = computed(() => document.value?.blocks[0])
const materialId = computed(() => pageImageId(block.value))
const currentNumber = computed(() => Number(block.value?.source_location.page_number ?? props.pageNumber ?? 0))
const analysis = computed(() => analyses.value.find(row => row.materialId === materialId.value))
const total = computed(() => document.value?.total ?? 0)
const text = computed(() => block.value?.content.text ?? '')
const canAnalyze = computed(() => props.pointId && materialId.value && imageUrl.value && !imageFailed.value && modelId.value && !loading.value && !props.busy)

async function load(): Promise<void> {
  const seq = ++generation
  document.value = null
  imageUrl.value = ''
  imageFailed.value = false
  error.value = ''
  analysisError.value = ''
  analyses.value = []
  analyzing.value = false
  loading.value = true
  try {
    const result = await loader.load(props.courseId, { pointId: props.pointId, pageNumber: props.pageNumber, teachingOnly: Boolean(props.pointId), offset: offset.value, limit: 1 })
    if (!result || seq !== generation) return
    document.value = result.document
    const id = pageImageId(result.document.blocks[0])
    const image = result.materials.find(asset => asset.id === id)
    imageUrl.value = image ? sourceImageUrl(image, props.courseId) : ''
    if (props.pointId) {
      try {
        const saved = await pdfPageApi.analyses(props.courseId, props.pointId)
        if (seq === generation) analyses.value = saved
      } catch { if (seq === generation) analysisError.value = '已保存的识图结果加载失败；可刷新重试，不影响原页阅读。' }
    }
  } catch (err) {
    if (seq === generation) error.value = err instanceof ApiError ? err.message : '教材原页加载失败，请重试。'
  } finally {
    if (seq === generation) loading.value = false
  }
}

async function analyze(force = false): Promise<void> {
  if (!canAnalyze.value || analyzing.value || !props.pointId || !materialId.value || !modelId.value) return
  const seq = generation
  analyzing.value = true
  analysisError.value = ''
  try {
    const result = await pdfPageApi.analyze(props.courseId, props.pointId, {
      materialId: materialId.value, modelConfigId: modelId.value, prompt: question.value, force,
    })
    if (seq === generation) analyses.value = [...analyses.value.filter(row => row.materialId !== result.materialId), result]
  } catch (err) {
    if (seq === generation) analysisError.value = err instanceof ApiError ? err.message : '识图失败。请确认所选模型支持图片输入，并检查网络后重试。'
  } finally { if (seq === generation) analyzing.value = false }
}

watch(() => props.models, models => {
  if (!models?.some(model => model.id === modelId.value)) modelId.value = models?.find(model => model.isDefault)?.id ?? models?.[0]?.id ?? null
}, { immediate: true })
watch(() => [props.courseId, props.pointId, props.pageNumber, offset.value] as const, (value, previous) => {
  if (previous && value.slice(0, 3).some((item, index) => item !== previous[index]) && offset.value !== 0) { offset.value = 0; return }
  void load()
}, { immediate: true })
onBeforeUnmount(() => { generation++; loader.dispose() })
</script>

<template>
  <section class="pdf-source-page" aria-label="教材原页" data-testid="pdf-source-page" :aria-busy="loading">
    <header class="page-tools">
      <strong>{{ currentNumber ? `PDF 第 ${currentNumber} 页` : '教材原页' }}</strong>
      <div class="page-buttons">
        <el-button v-if="!pageNumber" size="small" :disabled="loading || offset === 0" @click="offset--">上一页</el-button>
        <el-button v-if="!pageNumber" size="small" :disabled="loading || offset + 1 >= total" @click="offset++">下一页</el-button>
        <el-button size="small" :disabled="loading || analyzing" @click="load">刷新原页</el-button>
      </div>
    </header>
    <p class="source-note">原页图像保留公式与图表。点击图片放大；下方 OCR 文字仅供辅助核对。</p>
    <p v-if="loading" role="status">正在加载原页…</p>
    <p v-else-if="error" class="source-error" role="alert">{{ error }}</p>
    <template v-else>
      <el-image v-if="imageUrl && !imageFailed" :key="imageUrl" class="page-image" :src="imageUrl" :alt="`PDF 第 ${currentNumber} 页原图`" fit="contain" :preview-src-list="[imageUrl]" preview-teleported @error="imageFailed = true">
        <template #placeholder><p role="status">正在读取原页图像…</p></template>
      </el-image>
      <p v-else class="source-error" role="alert">{{ total ? '这页的原图不可用或加载失败。请刷新重试；旧课程可能没有保存页面快照，需重新导入才能补齐，已有记录不会自动覆盖。' : '当前学习内容没有可显示的 PDF 原页。请到课程详情检查来源及页面筛选。' }}</p>
      <details v-if="text" class="ocr-text"><summary>辅助 OCR / 提取文字（公式可能有误）</summary><pre>{{ text }}</pre></details>
      <div v-if="pointId && total" class="page-vision">
        <p class="source-note">只有点击「结合原页讲解」才会把当前页图片发送至所选模型，可能产生 API 费用。仅显示原图不会自动识图。</p>
        <label class="model-label">识图模型
          <el-select v-model="modelId" placeholder="选择支持视觉的模型" :disabled="analyzing || busy" aria-label="原页识图模型">
            <el-option v-for="model in models ?? []" :key="model.id" :value="model.id" :label="`${model.name} · ${model.modelName}`" />
          </el-select>
        </label>
        <p v-if="!models?.length" class="source-note">尚未配置模型。可在模型设置中添加支持图片输入的 OpenAI 兼容模型。</p>
        <el-input v-model="question" placeholder="可选：这页的哪部分需要讲解？" :maxlength="3000" :disabled="analyzing || busy" aria-label="原页识图问题" />
        <div class="page-buttons">
          <el-button type="primary" size="small" :loading="analyzing" :disabled="!canAnalyze" @click="analyze()">结合原页讲解</el-button>
          <el-button v-if="analysis" size="small" :disabled="!canAnalyze || analyzing" @click="analyze(true)">重新识图</el-button>
        </div>
        <p v-if="analysisError" role="alert" class="source-error">{{ analysisError }}</p>
        <div v-if="analysis" class="vision-result" aria-live="polite">
          <strong>第 {{ analysis.pageNumber }} 页 · 视觉分析已保存</strong>
          <p class="source-note">来自 {{ analysis.modelName }}。已加入此学习点的后续教学上下文；不会自动重写旧回答或推进学习阶段。仍需核对公式。</p>
          <p class="analysis-text">{{ analysis.explanation }}</p>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.pdf-source-page { min-width: 0; padding: 16px; color: var(--ml-text); }
.page-tools, .page-buttons { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.page-tools { justify-content: space-between; gap: 10px; }
.page-tools strong { font-size: 13px; }
.source-note { color: var(--ml-text-3); font-size: 12px; line-height: 1.7; margin: 10px 0; }
.page-image { display: block; width: 100%; min-height: 100px; background: #fff; border: 1px solid var(--ml-border); }
.page-image :deep(img) { display: block; width: 100%; height: auto; cursor: zoom-in; }
.source-error { color: var(--el-color-warning); font-size: 13px; line-height: 1.7; padding: 12px; border: 1px dashed var(--ml-border); }
.ocr-text { margin-top: 12px; font-size: 12px; color: var(--ml-text-2); }
.ocr-text summary { cursor: pointer; }
.ocr-text pre { white-space: pre-wrap; word-break: break-word; max-height: 200px; overflow: auto; line-height: 1.7; }
.page-vision { margin-top: 16px; border-top: 1px solid var(--ml-border); display: grid; gap: 10px; }
.model-label { display: grid; gap: 6px; color: var(--ml-text-2); font-size: 12px; }
.vision-result { padding-top: 12px; border-top: 1px solid var(--ml-border); font-size: 13px; }
.analysis-text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8; }
</style>
