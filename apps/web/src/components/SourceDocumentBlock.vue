<script setup lang="ts">
import { computed } from 'vue'
import type { SourceBlock } from '@/api/types'
import { sourceLocationLabel, sourceTableRows } from '@/utils/sourceDocument'
import SourceDocumentInline from './SourceDocumentInline.vue'
import SourceDocumentBlocks from './SourceDocumentBlocks.vue'

const props = defineProps<{ block: SourceBlock; imageUrls: Readonly<Record<number, string>> }>()
const headingLevel = computed(() => props.block.metadata.heading_level ?? (props.block.metadata.is_title ? 1 : 0))
const textTag = computed(() => headingLevel.value > 0 ? `h${Math.min(6, Math.max(1, headingLevel.value))}` : 'p')
const rows = computed(() => props.block.content_type === 'table' ? sourceTableRows(props.block.content) : [])
</script>

<template>
  <article class="source-block" :data-source-block="block.id" :data-source-order="block.order_index" :data-heading-level="headingLevel || undefined">
    <div class="source-location">{{ sourceLocationLabel(block.source_location) }}</div>
    <div v-if="block.hierarchy.length" class="source-hierarchy" aria-label="标题层级">
      <span v-for="(ancestor, index) in block.hierarchy" :key="ancestor.id ?? index">{{ index ? ' › ' : '' }}{{ ancestor.title }} (H{{ ancestor.level }})</span>
    </div>
    <div v-if="block.content_type === 'table'" class="source-table-scroll" tabindex="0" role="region" aria-label="源文档表格">
      <table>
        <caption>{{ block.content.rows }} 行 × {{ block.content.columns }} 列 · 保留合并关系</caption>
        <tbody>
          <tr v-for="(row, index) in rows" :key="index">
            <td v-for="cell in row" :key="cell.column" :rowspan="cell.row_span" :colspan="cell.col_span" :data-source-cell="`${cell.row}:${cell.column}`">
              <SourceDocumentBlocks :blocks="cell.blocks" :image-urls="imageUrls" />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <pre v-else-if="block.content_type === 'code_block'" class="source-code"><code :data-language="block.metadata.language || 'text'">{{ block.content.text }}</code></pre>
    <component :is="textTag" v-else class="source-text" :aria-level="headingLevel > 6 ? headingLevel : undefined">
      <SourceDocumentInline :content="block.content" :image-urls="imageUrls" />
      <span v-if="!block.content.text && !block.content.runs?.length" class="source-unavailable">此来源块没有可预览内容，请检查解析警告。</span>
    </component>
  </article>
</template>

<style scoped>
.source-block { padding: 10px 0; min-width: 0; }
.source-location, .source-hierarchy { color: var(--ml-text-3); font-size: 11px; line-height: 1.6; overflow-wrap: anywhere; }
.source-hierarchy { margin-bottom: 4px; }
.source-text { margin: 4px 0; color: var(--ml-text); line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 14px; }
h1.source-text { font-size: 24px; } h2.source-text { font-size: 21px; } h3.source-text { font-size: 18px; }
h4.source-text { font-size: 16px; } h5.source-text, h6.source-text { font-size: 14px; }
.source-code { overflow: auto; margin: 8px 0; padding: 14px 16px; border: 1px solid var(--ml-border-strong); border-radius: 6px; background: var(--ml-surface-2); color: var(--ml-text); font: 13px/1.65 var(--ml-font-mono, Consolas, monospace); white-space: pre; }
.source-table-scroll { overflow: auto; margin-top: 6px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
caption { text-align: left; font-size: 11px; color: var(--ml-text-3); padding-bottom: 6px; }
td { border: 1px solid var(--ml-border-strong); vertical-align: top; padding: 8px 12px; min-width: 60px; }
.source-unavailable { color: var(--ml-text-3); font-size: 12px; }
</style>
