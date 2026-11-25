import { ref } from 'vue'
import { defineStore } from 'pinia'

import { systemApi } from '@/api'
import { ApiError } from '@/api/client'
import type { TeachingMeta, TeachingStageMeta } from '@/api/types'

/** 按会话版本兜底，不能用新建会话的默认版本升级旧会话。 */
const FALLBACK_V1: TeachingStageMeta[] = [
  { key: 'TEACH', label: '讲解', goal: '', order: 1, family: 'lesson', optional: false },
  { key: 'DEMO', label: '演示', goal: '', order: 2, family: 'lesson', optional: false },
  { key: 'CHECK', label: '理解检查', goal: '', order: 3, family: 'check', optional: false },
  { key: 'PAIR', label: '共同实践', goal: '', order: 4, family: 'practice', optional: false },
  { key: 'VERIFY', label: '独立验证', goal: '', order: 5, family: 'verify', optional: false },
  { key: 'NEXT', label: '本节总结', goal: '', order: 6, family: 'next', optional: false },
]

const FALLBACK_V2: TeachingStageMeta[] = [
  { key: 'UNDERSTAND', label: '认识问题', goal: '', order: 1, family: 'lesson', optional: false },
  { key: 'TEACH', label: '讲解', goal: '', order: 2, family: 'lesson', optional: false },
  { key: 'DEMONSTRATE', label: '示范演示', goal: '', order: 3, family: 'lesson', optional: false },
  { key: 'INTERACT', label: '互动检查', goal: '', order: 4, family: 'check', optional: false },
  { key: 'PRACTICE', label: '引导练习', goal: '', order: 5, family: 'practice', optional: false },
  { key: 'VERIFY', label: '独立验证', goal: '', order: 6, family: 'verify', optional: false },
  { key: 'CONSOLIDATE', label: '巩固总结', goal: '', order: 7, family: 'consolidate', optional: true },
  { key: 'NEXT', label: '本节完成', goal: '', order: 8, family: 'next', optional: false },
]

/** 教学阶段与学科策略元数据：后端为准，前端只保留兜底。 */
export const useTeachingMetaStore = defineStore('teachingMeta', () => {
  const meta = ref<TeachingMeta | null>(null)
  const loading = ref(false)
  const error = ref('')
  let requested = false

  async function ensureLoaded(): Promise<void> {
    if (requested) return
    requested = true
    loading.value = true
    try {
      meta.value = await systemApi.teachingMeta()
    } catch (err) {
      error.value = err instanceof ApiError ? err.message : '教学元数据加载失败'
    } finally {
      loading.value = false
    }
  }

  function stagesFor(version?: number): TeachingStageMeta[] {
    const pipeline = meta.value?.pipelines?.[String(version ?? 1)]
    return pipeline?.length ? pipeline : version === 2 ? FALLBACK_V2 : FALLBACK_V1
  }

  function stageLabel(stage?: string | null, version?: number): string {
    if (!stage) return ''
    return stagesFor(version).find((item) => item.key === stage)?.label ?? stage
  }

  return { meta, loading, error, ensureLoaded, stagesFor, stageLabel }
})
