<script setup lang="ts">
import { computed } from 'vue'
import type { SourceBlock } from '@/api/types'
import { groupSourceBlocks } from '@/utils/sourceDocument'
import type { SourceGroup } from '@/utils/sourceDocument'
import SourceDocumentBlock from './SourceDocumentBlock.vue'

const props = withDefaults(defineProps<{
  blocks?: readonly SourceBlock[]
  groups?: readonly SourceGroup[]
  imageUrls: Readonly<Record<number, string>>
  parentLevel?: number
}>(), { parentLevel: 0 })
const entries = computed(() => props.groups ?? groupSourceBlocks(props.blocks ?? []))
function marker(block: SourceBlock): string {
  const list = block.metadata.list!
  return list.marker ?? (list.ordered ? (list.number !== undefined ? `${list.number}.` : '?') : '•')
}
</script>

<template>
  <div class="source-blocks">
    <template v-for="group in entries" :key="group.kind === 'block' ? group.block.id : group.items[0]?.block.id">
      <SourceDocumentBlock v-if="group.kind === 'block'" :block="group.block" :image-urls="imageUrls" />
      <component :is="group.ordered ? 'ol' : 'ul'" v-else class="source-list" :data-list-level="group.level"
        :style="{ marginInlineStart: `${Math.min(32, Math.max(0, group.level - parentLevel)) * 18}px` }">
        <li v-for="item in group.items" :key="item.block.id" :value="group.ordered ? item.block.metadata.list?.number : undefined">
          <div class="source-list-item">
            <span class="source-list-marker">{{ marker(item.block) }}</span>
            <SourceDocumentBlock :block="item.block" :image-urls="imageUrls" />
          </div>
          <SourceDocumentBlocks v-if="item.children.length" :groups="item.children" :image-urls="imageUrls" :parent-level="group.level" />
        </li>
      </component>
    </template>
  </div>
</template>

<style scoped>
.source-blocks { min-width: 0; }
.source-list { list-style: none; padding: 0; margin-top: 0; margin-bottom: 0; }
.source-list-item { display: grid; grid-template-columns: minmax(22px, max-content) minmax(0, 1fr); gap: 8px; }
.source-list-marker { padding-top: 30px; font-size: 13px; color: var(--ml-text-2); white-space: pre-wrap; }
</style>
