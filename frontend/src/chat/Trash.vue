<script setup lang="ts">
import type { ChatItem } from './catalog'

defineProps<{ items: ChatItem[]; disabled: boolean }>()
const emit = defineEmits<{ restore: [id: string]; empty: [] }>()
function empty() {
  if (window.confirm('永久清空本账号回收站中的全部会话及执行记录？无法撤销。主动保存的长期记忆将保留。')) emit('empty')
}
</script>

<template>
  <p>移入满 30 天后永久清理。长期记忆独立保留。</p>
  <button aria-label="清空回收站" :disabled="disabled || !items.length" @click="empty">清空回收站</button>
  <ul>
    <li v-for="item in items" :key="item.id">{{ item.title }}
      <button :disabled="disabled" @click="emit('restore', item.id)">恢复</button>
    </li>
  </ul>
</template>

<style scoped>
p { font-size: 13px; color: #65728a; }
ul { list-style: none; padding: 0; overflow-wrap: anywhere; }
button { font-size: 13px; color: #3154d2; }
button[aria-label] { color: #ad2735; }
</style>
