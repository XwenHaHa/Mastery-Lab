<script setup lang="ts">
import { computed } from 'vue'
import type { SourceBlock } from '@/api/types'

const props = defineProps<{ block: SourceBlock; imageUrls: Readonly<Record<number, string>> }>()
const content = computed(() => props.block.content)
function tableRows(table: NonNullable<typeof content.value.tables>[number]) {
  const starts = Array.from({ length: table.rows }, () => new Map<number, typeof table.cells[number]>())
  for (const cell of table.cells) if (cell.row >= 0 && cell.row < starts.length) starts[cell.row]!.set(cell.column, cell)
  const coveredThrough = new Map<number, number>()
  return starts.map((rowStarts, rowIndex) => {
    const row = []
    for (let column = 0; column < table.columns; column++) {
      if ((coveredThrough.get(column) ?? -1) >= rowIndex) continue
      const cell = rowStarts.get(column)
      if (!cell) { row.push({ key: `empty-${rowIndex}-${column}`, text: '', rowSpan: 1, colSpan: 1 }); continue }
      const rowSpan = Math.max(1, cell.row_span), colSpan = Math.max(1, cell.col_span)
      for (let covered = column; covered < column + colSpan; covered++) coveredThrough.set(covered, rowIndex + rowSpan - 1)
      row.push({ key: `${rowIndex}-${column}`, text: cell.text, rowSpan, colSpan })
    }
    return row
  })
}
</script>

<template>
  <article class="pptx-slide" :data-slide-number="content.slide_number">
    <div class="slide-kicker">幻灯片 {{ content.slide_number }} · 来源块 {{ block.order_index + 1 }}</div>
    <h4>{{ content.title || `第 ${content.slide_number} 张幻灯片` }}</h4>
    <section v-if="content.text_blocks?.length" class="slide-text" aria-label="幻灯片文本">
      <p v-for="item in content.text_blocks" :key="item.order_index" :data-shape-order="item.order_index">
        <strong v-if="item.role === 'title'">{{ item.text }}</strong>
        <template v-else>{{ item.text }}</template>
        <small v-if="item.position_emu">对象位置 {{ item.position_emu.x }}, {{ item.position_emu.y }} · {{ item.position_emu.cx }} × {{ item.position_emu.cy }} EMU</small>
      </p>
    </section>
    <section v-for="(table, tableIndex) in content.tables ?? []" :key="tableIndex" class="slide-table-wrap" tabindex="0" role="region" :aria-label="`幻灯片 ${content.slide_number} 表格`">
      <p class="slide-section-label">表格 · {{ table.rows }} 行 × {{ table.columns }} 列</p>
      <table><tbody><tr v-for="(row, rowIndex) in tableRows(table)" :key="rowIndex"><td v-for="cell in row" :key="cell.key" :rowspan="cell.rowSpan" :colspan="cell.colSpan">{{ cell.text }}</td></tr></tbody></table>
    </section>
    <section v-if="content.images?.length" class="slide-images" aria-label="幻灯片图片">
      <figure v-for="(image, index) in content.images" :key="`${image.image_key}-${index}`">
        <img v-if="image.material_id && imageUrls[image.material_id]" :src="imageUrls[image.material_id]" :alt="image.alt_text || '幻灯片图片（未进行图像识别）'" loading="lazy" />
        <div v-else class="image-placeholder">图片素材不可用</div>
        <figcaption>{{ image.alt_text || image.name || '图片 · 未进行图像识别' }}</figcaption>
      </figure>
    </section>
    <details v-if="content.speaker_notes" class="slide-notes">
      <summary>演讲者备注</summary>
      <p>{{ content.speaker_notes }}</p>
    </details>
  </article>
</template>

<style scoped>
.pptx-slide { min-width: 0; padding: 14px; border: 1px solid var(--ml-border); border-radius: 8px; background: var(--ml-surface); }
.slide-kicker, .slide-section-label { color: var(--ml-text-3); font-size: 12px; }
.pptx-slide h4 { margin: 8px 0 14px; color: var(--ml-text); font-size: 18px; }
.slide-text p { white-space: pre-wrap; line-height: 1.7; color: var(--ml-text); }
.slide-text small { display: block; color: var(--ml-text-3); font-size: 10px; }
.slide-table-wrap { overflow: auto; margin: 14px 0; }
.slide-table-wrap table { border-collapse: collapse; width: 100%; }
.slide-table-wrap td { border: 1px solid var(--ml-border-strong); padding: 8px; white-space: pre-wrap; }
.slide-images { display: flex; flex-wrap: wrap; gap: 12px; }
.slide-images figure { max-width: 260px; margin: 0; }
.slide-images img { display: block; max-width: 100%; max-height: 220px; object-fit: contain; }
.slide-images figcaption, .slide-notes p { color: var(--ml-text-2); font-size: 12px; white-space: pre-wrap; line-height: 1.7; }
.image-placeholder { padding: 18px; border: 1px dashed var(--ml-border); color: var(--ml-text-3); }
.slide-notes { margin-top: 14px; padding-top: 10px; border-top: 1px solid var(--ml-border); }
.slide-notes summary { cursor: pointer; color: var(--ml-text-2); font-size: 13px; }
</style>
