<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { DiagramPayload } from '@/api/types'

const props = defineProps<{ courseId: number; diagrams: readonly DiagramPayload[] }>()
const activeDiagramId = ref<number | null>(null)
const selectedNodeId = ref('')
const path = ref<string[]>([])
const active = computed(() => props.diagrams.find(item => item.id === activeDiagramId.value) ?? props.diagrams[0] ?? null)
const nodeById = computed(() => new Map((active.value?.nodes ?? []).map(node => [node.id, node])))
const adjacentEdges = computed(() => (active.value?.edges ?? []).filter(edge => edge.source === selectedNodeId.value || edge.target === selectedNodeId.value))
const nextEdges = computed(() => (active.value?.edges ?? []).filter(edge => edge.source === selectedNodeId.value))
const relatedIds = computed(() => new Set(adjacentEdges.value.flatMap(edge => [edge.source, edge.target])))
function persistState(): void {
  if (!active.value || typeof localStorage === 'undefined') return
  localStorage.setItem(`diagram-study:${props.courseId}:${active.value.id}`, JSON.stringify({ selectedNodeId: selectedNodeId.value, path: path.value }))
}
watch(active, diagram => {
  const firstNode = diagram?.nodes.find(node => node.node_type === 'start')?.id ?? diagram?.nodes[0]?.id ?? ''
  selectedNodeId.value = firstNode
  path.value = firstNode ? [firstNode] : []
  if (!diagram || typeof localStorage === 'undefined') return
  try {
    const saved = JSON.parse(localStorage.getItem(`diagram-study:${props.courseId}:${diagram.id}`) || 'null')
    if (saved && diagram.nodes.some(node => node.id === saved.selectedNodeId)) selectedNodeId.value = saved.selectedNodeId
    if (Array.isArray(saved?.path) && saved.path.every((id: unknown) => diagram.nodes.some(node => node.id === id))) path.value = saved.path
  } catch {
    selectedNodeId.value = firstNode
  }
}, { immediate: true })
watch([selectedNodeId, path], persistState)
function chooseNode(nodeId: string): void {
  selectedNodeId.value = nodeId
  path.value = [nodeId]
}
function advance(nodeId: string): void {
  selectedNodeId.value = nodeId
  path.value = [...path.value, nodeId]
}
</script>

<template>
  <section v-if="diagrams.length" class="diagram-study" aria-label="Interactive diagram study">
    <header><div><h4>Diagram study</h4><p>Deterministic extraction is limited to a Mermaid flowchart subset. Original source is retained for comparison.</p></div>
      <select v-model.number="activeDiagramId" aria-label="Choose a diagram">
        <option v-for="diagram in diagrams" :key="diagram.id" :value="diagram.id">{{ diagram.title || `Diagram ${diagram.id}` }} - {{ diagram.parse_status }}</option>
      </select>
    </header>
    <template v-if="active">
      <p v-if="active.parse_status !== 'parsed'" class="diagram-warning" role="status">This diagram syntax is not supported for automatic structuring. The source is retained and no guessed relationships were generated.</p>
      <p v-for="issue in active.issues" :key="issue.code" class="diagram-warning" role="status">{{ issue.message }}</p>
      <div v-if="active.nodes.length" class="diagram-layout">
        <div class="diagram-nodes" aria-label="Diagram nodes">
          <button v-for="node in active.nodes" :key="node.id" type="button"
            :aria-pressed="selectedNodeId === node.id" :class="{ selected: selectedNodeId === node.id, related: relatedIds.has(node.id) }"
            @click="chooseNode(node.id)">
            <small>{{ node.node_type }} - {{ node.id }}</small><strong>{{ node.label }}</strong>
          </button>
        </div>
        <div class="diagram-relations" aria-label="Node relationships">
          <p v-if="selectedNodeId">Selected node: <strong>{{ nodeById.get(selectedNodeId)?.label }}</strong></p>
          <button v-for="(edge, index) in adjacentEdges" :key="`${edge.source}-${edge.target}-${index}`" type="button"
            :class="{ active: edge.source === selectedNodeId || edge.target === selectedNodeId }"
            @click="chooseNode(edge.source === selectedNodeId ? edge.target : edge.source)">
            {{ nodeById.get(edge.source)?.label }} {{ edge.label ? `- ${edge.label} ->` : '->' }} {{ nodeById.get(edge.target)?.label }}
          </button>
          <div v-if="nextEdges.length && active.diagram_type === 'flowchart'" class="diagram-branches"><span>Continue from this node</span>
            <button v-for="(edge, index) in nextEdges" :key="`${edge.target}-${index}`" type="button" @click="advance(edge.target)">
              {{ edge.label || 'Next step' }} -> {{ nodeById.get(edge.target)?.label }}
            </button>
          </div>
          <p v-if="path.length" class="diagram-path">Path: {{ path.map(id => nodeById.get(id)?.label ?? id).join(' -> ') }}</p>
        </div>
      </div>
      <details class="diagram-source"><summary>Compare original Mermaid source</summary><pre>{{ active.source_content }}</pre></details>
    </template>
  </section>
</template>

<style scoped>
.diagram-study { margin: 18px 0; padding: 16px; border: 1px solid var(--ml-border); border-radius: 8px; background: var(--ml-surface); }
header { display:flex; justify-content:space-between; align-items:flex-start; gap:14px; } h4 { margin:0; color:var(--ml-text); font-size:15px; } header p,.diagram-warning,.diagram-path { color:var(--ml-text-3); font-size:12px; line-height:1.7; }
header p { margin:5px 0 0; } select { max-width:45%; background:var(--ml-surface-2); color:var(--ml-text); border:1px solid var(--ml-border-strong); padding:7px; border-radius:5px; }
.diagram-layout { display:grid; grid-template-columns:minmax(210px, 1fr) minmax(250px, 1fr); gap:18px; margin-top:14px; }
.diagram-nodes,.diagram-relations,.diagram-branches { display:grid; align-content:start; gap:8px; }
.diagram-nodes button,.diagram-relations button { padding:9px 11px; text-align:left; color:var(--ml-text-2); background:var(--ml-surface-2); border:1px solid var(--ml-border); border-radius:6px; cursor:pointer; }
.diagram-nodes button { display:grid; gap:4px; } .diagram-nodes small { color:var(--ml-text-3); font-size:10px; } .diagram-nodes strong { color:var(--ml-text); font-size:13px; }
.diagram-nodes button.selected,.diagram-relations button.active { border-color:var(--el-color-primary); box-shadow:0 0 0 1px var(--el-color-primary); }
.diagram-nodes button.related { background:color-mix(in srgb, var(--el-color-primary) 10%, var(--ml-surface-2)); }
.diagram-relations p,.diagram-branches span { margin:0; color:var(--ml-text-2); font-size:12px; } .diagram-branches { border-top:1px solid var(--ml-border); padding-top:10px; }
.diagram-path { padding:10px; background:var(--ml-surface-2); overflow-wrap:anywhere; } .diagram-source { margin-top:14px; color:var(--ml-text-2); font-size:12px; } .diagram-source summary { cursor:pointer; } pre { overflow:auto; padding:12px; background:var(--ml-surface-2); color:var(--ml-text); white-space:pre-wrap; }
@media(max-width:800px){.diagram-layout{grid-template-columns:1fr}header{flex-direction:column}select{max-width:100%}}
</style>
