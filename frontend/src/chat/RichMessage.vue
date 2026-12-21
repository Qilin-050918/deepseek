<script setup lang="ts">
import { shallowRef, watch } from 'vue'
import { renderBlocks, type Block } from './render'
import MessageBlocks from './MessageBlocks.vue'
const props = defineProps<{ text: string; complete: boolean }>()
const blocks = shallowRef<Block[]>()
watch(() => [props.text, props.complete], async (_, __, cleanup) => {
  blocks.value = undefined
  if (!props.complete) return
  let active = true
  cleanup(() => { active = false })
  try {
    const parsed = await renderBlocks(props.text)
    if (active) blocks.value = parsed
  } catch { /* 解析失败仍以纯文本呈现原文 */ }
}, { immediate: true })
</script>
<template>
  <div class="rich">
    <span v-if="!blocks" class="stream-text">{{ text }}</span>
    <MessageBlocks v-else :blocks="blocks" />
  </div>
</template>
<style scoped>
.rich { min-width:0; white-space:normal; overflow-wrap:anywhere }
.stream-text { white-space:pre-wrap }
.rich :deep(.markup) { overflow-x:auto }
.rich :deep(.markup p) { margin:.5em 0 }
.rich :deep(.markup h2) { font-size:1.35em; margin:1em 0 .5em; color:inherit }
.rich :deep(.markup table) { border-collapse:collapse; display:block; width:fit-content; max-width:100%; overflow:auto }
.rich :deep(.markup th), .rich :deep(.markup td) { border:1px solid #899dbc66; padding:6px 10px; min-width:5em }
.rich :deep(.markup th), .rich :deep(.markup code) { background:#8a9cbe22 }
.rich :deep(blockquote) { border-left:3px solid var(--accent,#365fee); margin:12px 0; padding-left:14px }
.rich :deep(.markup svg .node rect), .rich :deep(.markup svg .node polygon) { fill:#edf2ff; stroke:#4764b9 }
.rich :deep(.markup svg .flowchart-link) { fill:none; stroke:#69758b }
.rich :deep(.markup svg .flowchart-link .marker) { fill:#536584; stroke:none }
.rich :deep(.markup svg text) { fill:#203152 }
.rich :deep(.markup a) { color:var(--accent,#365fee) }
</style>
