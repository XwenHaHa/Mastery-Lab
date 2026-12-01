import type { CourseSourceType } from '@/api/types'

const LABELS: Record<CourseSourceType, string> = { markdown: 'Markdown', pdf: 'PDF', docx: 'DOCX', pptx: 'PPTX', web: '网页' }
export const COURSE_FILE_MAX_BYTES = 20 * 1024 * 1024
const ALLOWED_EXTENSIONS = new Set(['.md', '.markdown', '.txt', '.pdf', '.docx', '.pptx'])

export function sourceTypeLabel(type: unknown, compact = false): string {
  if (type === 'markdown' && compact) return 'MD'
  return typeof type === 'string' && Object.hasOwn(LABELS, type) ? LABELS[type as CourseSourceType] : '未知格式'
}

/** Extension/size checks are UX only. The backend validates the actual package. */
export function validateCourseFile(file: { name: string; size: number }): string {
  const dot = file.name.lastIndexOf('.')
  const ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : ''
  if (!ALLOWED_EXTENSIONS.has(ext)) {
    return `不支持的文件类型 ${ext || '（无扩展名）'}，请选择 Markdown（.md/.markdown/.txt）、PDF（.pdf）、DOCX（.docx）或 PPTX（.pptx）。不支持 .doc / .docm / .ppt。`
  }
  if (file.size > COURSE_FILE_MAX_BYTES) return '文件超过 20 MB 上限。'
  if (file.size <= 0) return '文件是空的（0 字节），请选择有内容的教材。'
  return ''
}
