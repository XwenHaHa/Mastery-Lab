import type { PdfPageChoice, PdfPageRole, SourceBlock } from '@/api/types'
export const pageRoles: Record<PdfPageRole, string> = {
  body: '正文', guide: '学习导读', cover: '封面 / 扉页', copyright: '版权', contents: '目录', preface: '前言 / 可选阅读', unknown: '待确认',
}
export function teachingPoints<T extends { teachingEnabled?: boolean }>(points: readonly T[]): T[] {
  return points.filter(point => point.teachingEnabled !== false)
}
export function suggestedPages(pages: readonly PdfPageChoice[]): PdfPageChoice[] {
  return pages.map(page => ({ ...page, role: page.suggestedRole, included: page.suggestedIncluded }))
}
export function pageImageId(block: SourceBlock | undefined): number | null {
  if (!block) return null
  const ids = [...(block.content.runs ?? []).map(run => run.material_id), ...(block.material_refs ?? [])]
  return ids.find((id): id is number => typeof id === 'number' && Number.isSafeInteger(id) && id > 0) ?? null
}
