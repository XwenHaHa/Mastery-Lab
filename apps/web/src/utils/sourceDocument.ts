import { safeMaterialUrl } from './materials'
import type { MaterialAsset, SourceBlock, SourceContent, SourceDocumentQuery, SourceLocation, SourceTableCell } from '@/api/types'

/** Links never become image sources. Only explicit, non-obfuscated safe protocols. */
export function safeSourceHref(value: unknown): string {
  if (typeof value !== 'string' || value.trim() !== value || /[\u0000-\u0020\u007f\\]/.test(value)) return ''
  if (!/^(https?:\/\/|mailto:)/i.test(value)) return ''
  try {
    const url = new URL(value)
    return ['https:', 'http:', 'mailto:'].includes(url.protocol) && !url.username && !url.password ? value : ''
  } catch { return '' }
}

export function sourceDocumentQuery(query: SourceDocumentQuery = {}): string {
  const search = new URLSearchParams()
  if (Number.isSafeInteger(query.pageNumber) && (query.pageNumber ?? 0) > 0) search.set('pageNumber', String(query.pageNumber))
  if (query.teachingOnly) search.set('teachingOnly', 'true')
  if (Number.isSafeInteger(query.pointId) && (query.pointId ?? 0) > 0) search.set('pointId', String(query.pointId))
  search.set('offset', String(Number.isSafeInteger(query.offset) ? Math.max(0, query.offset!) : 0))
  search.set('limit', String(Number.isSafeInteger(query.limit) ? Math.max(1, Math.min(200, query.limit!)) : 100))
  return `?${search}`
}

export function collectSourceMaterialIds(blocks: readonly SourceBlock[]): number[] {
  const ids = new Set<number>()
  const add = (id: unknown) => { if (typeof id === 'number' && Number.isSafeInteger(id) && id > 0) ids.add(id) }
  const visit = (items: readonly SourceBlock[]) => {
    for (const block of items) {
      block.material_refs?.forEach(add)
      block.content.runs?.forEach(run => add(run.material_id))
      block.content.cells?.forEach(cell => visit(cell.blocks))
    }
  }
  visit(blocks)
  return [...ids]
}

export function sourceLocationLabel(location: SourceLocation): string {
  if (location.page_number !== undefined) return `PDF page ${location.page_number} (quality: ${String(location.quality ?? 'unrated')})`
  if (location.slide_number !== undefined) return `幻灯片 ${location.slide_number}`
  const parts = [location.part]
  if (location.table_index !== undefined) parts.push(`表格 ${location.table_index}`)
  if (location.row !== undefined) parts.push(`行 ${location.row}`)
  if (location.column !== undefined) parts.push(`列 ${location.column}`)
  if (location.paragraph_index !== undefined) parts.push(`段落 ${location.paragraph_index}`)
  return parts.filter(Boolean).join(' · ')
}

type SourceTableDisplayCell = SourceTableCell & { placeholder?: true }

/** Fill omitted grid cells, but leave rowspan/colspan coverage to the native table. */
export function sourceTableRows(content: SourceContent): SourceTableDisplayCell[][] {
  const starts = Array.from({ length: content.rows ?? 0 }, () => new Map<number, SourceTableCell>())
  for (const cell of content.cells ?? []) {
    if (Number.isSafeInteger(cell.row) && cell.row > 0 && cell.row <= starts.length) starts[cell.row - 1]!.set(cell.column, cell)
  }
  // Last row occupied in each column. Derived display cells never mutate the snapshot.
  const coveredThrough = new Map<number, number>()
  return starts.map((rowStarts, index) => {
    const row = index + 1
    const result: SourceTableDisplayCell[] = []
    for (let column = 1; column <= (content.columns ?? 0); column++) {
      if ((coveredThrough.get(column) ?? 0) >= row) continue
      const cell = rowStarts.get(column)
      if (cell) {
        result.push(cell)
        for (let covered = column; covered < column + cell.col_span; covered++) {
          coveredThrough.set(covered, row + cell.row_span - 1)
        }
      } else {
        result.push({ row, column, row_span: 1, col_span: 1, blocks: [], placeholder: true })
      }
    }
    return result
  })
}

export type SourceGroup = { kind: 'block'; block: SourceBlock } | SourceListGroup
export interface SourceListGroup {
  kind: 'list'
  ordered: boolean
  level: number
  items: { block: SourceBlock; children: SourceGroup[] }[]
}

/** A page can start mid-list. Preserve the level without inventing missing ancestors. */
export function groupSourceBlocks(blocks: readonly SourceBlock[]): SourceGroup[] {
  let index = 0
  const listing = (block: SourceBlock | undefined) => block?.metadata.list
  const readList = (): SourceListGroup => {
    const meta = listing(blocks[index])!
    const group: SourceListGroup = { kind: 'list', ordered: meta.ordered, level: meta.level, items: [] }
    while (index < blocks.length) {
      const current = listing(blocks[index])
      if (!current || current.level !== group.level || current.ordered !== group.ordered) break
      const item = { block: blocks[index++]!, children: [] as SourceGroup[] }
      while (index < blocks.length && (listing(blocks[index])?.level ?? -1) > group.level) item.children.push(readList())
      group.items.push(item)
    }
    return group
  }
  const groups: SourceGroup[] = []
  while (index < blocks.length) {
    if (listing(blocks[index])) groups.push(readList())
    else groups.push({ kind: 'block', block: blocks[index++]! })
  }
  return groups
}

/** Resolve only assets actually returned by this course's material API. */
export function sourceImageUrl(asset: MaterialAsset, courseId: number): string {
  if (asset.courseId !== courseId || asset.kind !== 'image' || !['image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(asset.mimeType)) return ''
  return safeMaterialUrl(asset.url, courseId, asset.id)
}
