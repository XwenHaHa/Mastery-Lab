<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { modelApi } from '@/api'
import { ApiError } from '@/api/client'
import { useModelStore } from '@/stores/models'
import { createPayload, exportModels, maxFileBytes, pendingModels, previewModels, readModels, type ImportRow } from '@/utils/modelTransfer'

const store = useModelStore()
const picker = ref<HTMLInputElement>()
const rows = ref<ImportRow[]>([])
const visible = ref(false)
const reading = ref(false)
const exporting = ref(false)
const saving = ref(false)
const emptyTarget = ref(false)
const error = ref('')
const pending = computed(() => pendingModels(rows.value, emptyTarget.value))
const ready = computed(() => pending.value.length > 0 && pending.value.every(row => row.key.trim()))
const stateLabels = { pending: '待新增', existing: '已有同名，跳过', duplicate: '文件内重名，跳过', created: '已新增' }
let active = true

function reset(): void {
  for (const row of rows.value) row.key = ''
  rows.value = []
  error.value = ''
}
onBeforeUnmount(() => { active = false; reset() })

async function download(): Promise<void> {
  if (exporting.value) return
  exporting.value = true
  try {
    const text = exportModels(await modelApi.list())
    if (!active) return
    const url = URL.createObjectURL(new Blob([text], { type: 'application/json;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'mastery-lab-models.json'
    document.body.append(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (cause) {
    if (active) ElMessage.error(cause instanceof Error ? cause.message : '导出配置失败')
  } finally { exporting.value = false }
}

async function selectFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || reading.value || saving.value) return
  reset()
  reading.value = true
  try {
    if (file.size > maxFileBytes) throw new Error('配置文件不能超过 1 MiB。')
    const models = readModels(await file.text())
    const existing = await modelApi.list()
    if (!active) return
    emptyTarget.value = existing.length === 0
    rows.value = previewModels(models, existing)
    visible.value = true
  } catch (cause) {
    if (active) ElMessage.error(cause instanceof Error ? cause.message : '无法读取配置文件')
  } finally { reading.value = false }
}

async function confirmImport(): Promise<void> {
  if (saving.value || !ready.value) return
  saving.value = true
  error.value = ''
  try {
    for (const row of pending.value) {
      if (!active) return
      try {
        await modelApi.create(createPayload(row))
        row.state = 'created'
      } catch (cause) {
        if (!(cause instanceof ApiError && cause.status === 409)) {
          error.value = `「${row.name}」未能确认保存。${cause instanceof ApiError ? cause.message : '请稍后重试。'}`
          return
        }
        row.state = 'existing'
      }
      row.key = ''
    }
    if (!active) return
    const created = rows.value.filter(row => row.state === 'created').length
    ElMessage.success(`导入完成：新增 ${created} 项，跳过 ${rows.value.length - created} 项`)
    visible.value = false
  } finally {
    if (active) await store.load()
    saving.value = false
  }
}
</script>

<template>
  <input ref="picker" type="file" accept=".json,application/json" hidden @change="selectFile" />
  <el-button :loading="reading" @click="picker?.click()">导入 JSON</el-button>
  <el-button :disabled="store.loading || !store.count || !!store.error" :loading="exporting" @click="download">导出 JSON</el-button>

  <el-dialog v-model="visible" title="导入模型配置" width="min(620px, 94vw)" destroy-on-close
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @closed="reset">
    <p class="intro">待新增 {{ pending.length }} 项。请核对接口地址，只为信任的地址填写 API Key。文件本身不含密钥。</p>
    <p class="ml-muted">{{ emptyTarget ? '当前没有配置，将优先使用文件中的默认模型；未标记时使用第一项。' : '同名配置会跳过，已有密钥和当前默认模型都不会更改。' }}</p>
    <ul class="preview">
      <li v-for="(row, index) in rows" :key="index">
        <div class="row-title">
          <strong>{{ row.name }}</strong>
          <span v-if="row.isDefault" class="ml-muted">来源默认</span>
          <el-tag size="small" :type="row.state === 'pending' ? 'primary' : 'info'">{{ stateLabels[row.state] }}</el-tag>
        </div>
        <div class="model-address">{{ row.modelName }} · {{ row.baseUrl }}</div>
        <el-input v-if="row.state === 'pending'" v-model="row.key" type="password" show-password
          :aria-label="`${row.name} 的 API Key`" placeholder="重新填写 API Key" autocomplete="new-password" :maxlength="400" :disabled="saving" />
      </li>
    </ul>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">{{ pending.length ? '取消' : '关闭' }}</el-button>
      <el-button type="primary" :disabled="!ready" :loading="saving" @click="confirmImport">确认导入</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.intro { margin-top: 0; }
.preview { list-style: none; margin: 16px 0; padding: 0; max-height: 48vh; overflow: auto; }
.preview li { padding: 12px 2px; border-top: 1px solid var(--ml-border); overflow-wrap: anywhere; }
.row-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.model-address { margin: 6px 0; font: 12px/1.6 var(--ml-font-mono, monospace); }
</style>
