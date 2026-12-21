<script setup lang="ts">
import type { Block } from './render'
import CodeBlock from './CodeBlock.vue'
defineProps<{blocks:Block[]}>()
</script>
<template>
  <template v-for="(part,i) in blocks" :key="i">
    <div v-if="'html' in part" class="markup" v-html="part.html"></div>
    <CodeBlock v-else-if="'code' in part" :code="part.code" :language="part.language" />
    <component v-else :is="part.tag" :start="part.start">
      <MessageBlocks :blocks="part.children" />
    </component>
  </template>
</template>
