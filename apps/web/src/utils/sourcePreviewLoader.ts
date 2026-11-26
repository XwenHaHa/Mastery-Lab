import type { MaterialAsset, SourceDocumentPage, SourceDocumentQuery } from '@/api/types'
import { collectSourceMaterialIds } from './sourceDocument'

interface SourcePreviewTransport {
  document: (courseId: number, query: SourceDocumentQuery, signal: AbortSignal) => Promise<SourceDocumentPage>
  material: (courseId: number, materialId: number, signal: AbortSignal) => Promise<MaterialAsset>
}

/** Abort is best-effort; the generation check also protects transports that ignore it. */
export function createSourcePreviewLoader(transport: SourcePreviewTransport) {
  let generation = 0
  let controller: AbortController | undefined
  let disposed = false
  return {
    async load(courseId: number, query: SourceDocumentQuery) {
      if (disposed) return null
      const current = ++generation
      controller?.abort()
      const active = new AbortController()
      controller = active
      const isCurrent = () => !disposed && current === generation
      try {
        const document = await transport.document(courseId, query, active.signal)
        if (!isCurrent()) return null
        const ids = document.available ? collectSourceMaterialIds(document.blocks) : []
        const materials: MaterialAsset[] = []
        // A document page can contain many inline images. Bound concurrent requests.
        let cursor = 0
        await Promise.all(Array.from({ length: Math.min(6, ids.length) }, async () => {
          while (isCurrent() && cursor < ids.length) {
            const id = ids[cursor++]!
            try {
              const asset = await transport.material(courseId, id, active.signal)
              if (isCurrent() && asset.courseId === courseId && asset.id === id) materials.push(asset)
            } catch { /* Missing/deleted/denied images get an explicit placeholder, never a guessed URL. */ }
          }
        }))
        return isCurrent() ? { document, materials } : null
      } catch (error) {
        if (!isCurrent()) return null
        throw error
      }
    },
    dispose() { disposed = true; generation++; controller?.abort() },
  }
}
