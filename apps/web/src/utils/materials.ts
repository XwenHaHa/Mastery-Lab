import { apiBase } from '@/api/client'

/** Only render a server-supplied, exact, course-scoped content URL. Never invent a fallback. */
export function safeMaterialUrl(url: unknown, courseId: number, materialId: number): string {
  if (typeof url !== 'string' || !Number.isSafeInteger(courseId) || courseId <= 0 ||
      !Number.isSafeInteger(materialId) || materialId <= 0) return ''
  const origin = typeof window === 'undefined' ? 'http://localhost' : window.location.origin
  try {
    const base = new URL(apiBase, origin)
    if (!['http:', 'https:'].includes(base.protocol)) return ''
    const path = `${base.pathname.replace(/\/$/, '')}/courses/${courseId}/materials/${materialId}/content`
    if (url === path) return `${base.origin === origin ? '' : base.origin}${path}`
    return url === `${base.origin}${path}` ? url : ''
  } catch { return '' }
}

export function materialReference(markdown: string): number | null {
  const match = /^material:\/\/([1-9]\d*)$/.exec(markdown)
  return match && Number.isSafeInteger(Number(match[1])) ? Number(match[1]) : null
}

/** Material captions are untrusted text, not Markdown instructions. */
export function materialMarkdown(id: number, caption: string, kind: string): string {
  // Our small renderer does not interpret backslash escapes. Use literal full-width
  // delimiters so captions cannot close the label and introduce links or images.
  const label = caption.replace(/[\r\n]/g, ' ').replace(/[\\`*_[\]<>()!$|~]/g,
    (char) => String.fromCharCode(char.charCodeAt(0) + 0xfee0))
  return `${kind === 'image' ? '!' : ''}[${label}](material://${id})`
}
