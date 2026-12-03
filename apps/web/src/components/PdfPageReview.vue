<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { pdfPageApi } from '@/api'
import { ApiError } from '@/api/client'
import type { PdfPageReview, PdfPageChoice } from '@/api/types'
import { pageRoles, suggestedPages } from '@/utils/pdfPages'
import PdfSourcePage from './PdfSourcePage.vue'
const props = defineProps<{ courseId: number }>()
const emit = defineEmits<{ saved: [] }>()
const open = ref(false)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const snapshot = ref<PdfPageReview | null>(null)
const pages = ref<PdfPageChoice[]>([])
const selected = ref(0)
let generation = 0
const included = computed(() => pages.value.filter(page => page.included).length)
const changed = computed(() => pages.value.some((page, index) => page.included !== snapshot.value?.pages[index]?.included || page.role !== snapshot.value?.pages[index]?.role))
async function load(): Promise<void> {
  const seq = ++generation
  loading.value = true
  error.value = ''
  try {
    const result = await pdfPageApi.review(props.courseId)
    if (seq !== generation) return
    snapshot.value = result
    pages.value = result.pages.map(page => ({ ...page }))
    selected.value = result.pages[0]?.pageNumber ?? 0
  } catch (err) { if (seq === generation) error.value = err instanceof ApiError ? err.message : '页面筛选加载失败' }
  finally { if (seq === generation) loading.value = false }
}
function show(): void { open.value = true; void load() }
function reset(): void { pages.value = snapshot.value?.pages.map(page => ({ ...page })) ?? [] }
async function save(): Promise<void> {
  if (!snapshot.value || saving.value) return
  try {
    await ElMessageBox.confirm(`将保留 ${included.value} 页参与教学，${pages.value.length - included.value} 页作为非教学阅读。原文、已有会话与学习记录不会删除，也不会重新排序。`, '确认页面教学范围', { confirmButtonText: '确认保存', cancelButtonText: '返回检查' })
  } catch { return }
  const seq = generation
  saving.value = true
  error.value = ''
  try {
    const result = await pdfPageApi.save(props.courseId, snapshot.value.revision, pages.value)
    if (seq !== generation) return
    snapshot.value = result
    pages.value = result.pages.map(page => ({ ...page }))
    ElMessage.success('页面范围已保存，原页与学习记录仍保留')
    emit('saved')
  } catch (err) { if (seq === generation) error.value = err instanceof ApiError ? err.message : '保存失败，请重试' }
  finally { if (seq === generation) saving.value = false }
}
onBeforeUnmount(() => { generation++ })
</script>

<template>
  <section class="pdf-review-entry">
    <div><strong>PDF 页面教学范围</strong><p>封面、版权、目录不必作为课程；前言可选阅读，导读和混合正文请人工核对。所有页面均可恢复。</p></div>
    <el-button @click="show">预览 / 调整页面</el-button>
  </section>
  <el-dialog v-model="open" title="PDF 页面筛选 · 先预览，再确认" width="min(1180px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" destroy-on-close>
    <p class="review-note">规则只提供建议，不会因为某页叫「引言」就删除。逐页组织不等于已识别语义知识点。修改类型不会自动改动教学开关。</p>
    <p v-if="error" role="alert" class="review-error">{{ error }} <el-button link @click="load">刷新预览</el-button></p>
    <p v-if="loading" role="status">正在读取页面…</p>
    <p v-else-if="snapshot && !snapshot.available">旧课程缺少 PDF 来源快照，无法可靠筛选。需要重新导入；本次不会改动已有记录。</p>
    <template v-else-if="snapshot?.available">
      <div class="review-toolbar">
        <span>参与教学 {{ included }} / {{ pages.length }} 页</span>
        <el-button size="small" :disabled="saving" @click="pages = suggestedPages(pages)">填入建议（尚未保存）</el-button>
        <el-button size="small" :disabled="saving || !changed" @click="reset">撤销未保存修改</el-button>
      </div>
      <div class="review-layout">
        <div class="review-list">
          <article v-for="page in pages" :key="page.pageNumber" class="review-row" :class="{ selected: selected === page.pageNumber }">
            <div class="row-top"><button type="button" @click="selected = page.pageNumber">原 PDF 第 {{ page.pageNumber }} 页 ↗</button><el-switch v-model="page.included" :disabled="saving" :aria-label="`第 ${page.pageNumber} 页参与教学`" inline-prompt active-text="教学" inactive-text="阅读" /></div>
            <el-select v-model="page.role" size="small" :disabled="saving" :aria-label="`第 ${page.pageNumber} 页类型`"><el-option v-for="(label, role) in pageRoles" :key="role" :value="role" :label="label" /></el-select>
            <p>{{ page.reason }} · 建议：{{ pageRoles[page.suggestedRole] }}</p>
            <p class="excerpt">{{ page.excerpt || '未提取到文字，请查看右侧原页。' }}</p>
          </article>
        </div>
        <div class="review-image"><PdfSourcePage v-if="selected" :key="`${courseId}-${selected}`" :course-id="courseId" :page-number="selected" /></div>
      </div>
    </template>
    <template #footer><span class="review-note">关闭不保存 · 排除不删除 · 学习记录保留</span><el-button :disabled="saving" @click="open = false">关闭</el-button><el-button type="primary" :loading="saving" :disabled="!changed || loading" @click="save">确认保存教学范围</el-button></template>
  </el-dialog>
</template>

<style scoped>
.pdf-review-entry { display: flex; align-items: center; justify-content: space-between; gap: 20px; border: 1px solid var(--ml-border); border-radius: 6px; padding: 16px 20px; margin: 18px 0; }
.pdf-review-entry strong { font-size: 14px; }
.pdf-review-entry p, .review-note { font-size: 12px; color: var(--ml-text-3); line-height: 1.7; margin: 5px 0; }
.review-toolbar { display: flex; align-items: center; gap: 10px; margin: 14px 0; }
.review-layout { display: grid; grid-template-columns: 350px minmax(0, 1fr); height: min(62vh, 680px); border: 1px solid var(--ml-border); }
.review-list, .review-image { overflow: auto; min-width: 0; }
.review-list { border-right: 1px solid var(--ml-border); }
.review-row { padding: 12px; border-bottom: 1px solid var(--ml-border); }
.review-row.selected { background: var(--ml-surface-2); box-shadow: inset 3px 0 var(--ml-accent); }
.row-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.row-top button { background: none; border: 0; padding: 0; color: var(--ml-accent); font: inherit; cursor: pointer; }
.review-row p { font-size: 11px; color: var(--ml-text-3); line-height: 1.6; margin: 8px 0 0; }
.excerpt { white-space: pre-wrap; max-height: 48px; overflow: hidden; }
.review-error { color: var(--el-color-warning); }
@media (max-width: 760px) { .review-layout { grid-template-columns: minmax(160px, 40%) minmax(0, 1fr); } }
</style>
