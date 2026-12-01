<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import katex from 'katex'
import type { SourceContent, SourceRun } from '@/api/types'
import { safeSourceHref } from '@/utils/sourceDocument'

const props = defineProps<{ content: SourceContent; imageUrls: Readonly<Record<number, string>> }>()
const broken = ref(new Set<number>())
watch(() => [props.content, props.imageUrls], () => { broken.value = new Set() })
const runs = computed<readonly SourceRun[]>(() => props.content.runs?.length ? props.content.runs : [{ text: props.content.text ?? '' }])
const formulaPattern = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|(?<!\\)\$(?!\$)[^$\n]+?(?<!\\)\$)/g
const formattedRuns = computed(() => runs.value.map(run => ({ ...run, segments: textSegments(run.text ?? '') })))
function textSegments(text: string): { value: string; formula: boolean; html: string | null }[] {
  const segments: { value: string; formula: boolean; html: string | null }[] = []
  let cursor = 0
  for (const match of text.matchAll(formulaPattern)) {
    const index = match.index ?? 0
    if (index > cursor) segments.push({ value: text.slice(cursor, index), formula: false, html: null })
    const value = match[0]
    const expression = value.startsWith('$$') ? value.slice(2, -2) : value.startsWith('\\[') ? value.slice(2, -2) : value.slice(1, -1)
    if (/^[\d.,\s]+$/.test(expression.trim())) {
      segments.push({ value, formula: false, html: null })
    } else {
      let html: string | null = null
      try {
        html = katex.renderToString(expression, { displayMode: value.startsWith('$$') || value.startsWith('\\['), throwOnError: true, trust: false, strict: false })
      } catch {
        html = null
      }
      segments.push({ value, formula: true, html })
    }
    cursor = index + value.length
  }
  if (cursor < text.length || !segments.length) segments.push({ value: text.slice(cursor), formula: false, html: null })
  return segments
}
function imageUrl(run: SourceRun): string {
  return run.material_id && !broken.value.has(run.material_id) ? props.imageUrls[run.material_id] ?? '' : ''
}
function markBroken(id?: number): void {
  if (id) broken.value = new Set([...broken.value, id])
}
</script>

<template>
  <span v-for="(run, index) in formattedRuns" :key="index" class="source-run">
    <component :is="safeSourceHref(run.href) ? 'a' : 'span'" :href="safeSourceHref(run.href) || undefined"
      :target="safeSourceHref(run.href) ? '_blank' : undefined" :rel="safeSourceHref(run.href) ? 'noopener noreferrer' : undefined">
      <component :is="run.bold ? 'strong' : 'span'"><component :is="run.italic ? 'em' : 'span'"><component :is="run.underline ? 'u' : 'span'">
        <template v-if="run.image_key || run.material_id">
          <img v-if="imageUrl(run)" :src="imageUrl(run)" :alt="run.text || '教材图片（未进行图像识别）'"
            class="source-inline-image" loading="lazy" referrerpolicy="no-referrer" @error="markBroken(run.material_id)" />
          <span v-else class="source-image-missing" role="note">[图片缺失或不可用{{ run.text ? `：${run.text}` : '' }}]</span>
        </template>
        <template v-else>
          <template v-for="(segment, segmentIndex) in run.segments" :key="segmentIndex">
            <span v-if="segment.formula && segment.html" class="source-math" v-html="segment.html"></span>
            <span v-else>{{ segment.value }}</span>
          </template>
        </template>
      </component></component></component>
    </component>
  </span>
</template>

<style scoped>
a { color: var(--ml-accent); text-decoration: underline; text-underline-offset: 3px; }
.source-inline-image { max-width: 100%; max-height: 360px; object-fit: contain; vertical-align: middle; margin: 4px 6px; }
.source-image-missing { color: var(--ml-text-3); border: 1px dashed var(--ml-border-strong); padding: 2px 5px; font-size: 12px; }
.source-math { white-space: normal; }
</style>
