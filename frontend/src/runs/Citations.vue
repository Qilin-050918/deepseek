<script setup lang="ts">
import { computed } from 'vue'
import type { RunEvent } from './types'

const props = defineProps<{ events?: RunEvent[] }>()
const documents = computed(() => (props.events ?? []).flatMap(({ type, data }) => {
  if (type !== 'citation' || !data.title || !data.locator || !data.file_id || !data.id ||
      !Number.isSafeInteger(data.id) || data.id < 1 || !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(data.file_id)) return []
  const page = /^第 (\d+) 页$/.exec(data.locator)?.[1]
  const time = /^(?:音轨|画面) (\d{2}):([0-5]\d\.\d{3})(?:–|$)/.exec(data.locator)
  const target = page ? `#page=${page}` : time ? `#t=${Number(time[1]) * 60 + Number(time[2])}` : ''
  const url = `/api/files/${data.file_id}/preview${target}`
  return [{ ...data, url }]
}))
const sources = computed(() => (props.events ?? []).flatMap(({ type, data }) => {
  if (type !== 'citation' || !data.title || !data.url || !data.id || !Number.isSafeInteger(data.id) || data.id < 1) return []
  try {
    if (/[\s\\]/.test(data.url)) return []
    const link = new URL(data.url)
    if (link.protocol !== 'https:' || link.username || link.password || link.port ||
        !/\.[a-z]{2,63}$/.test(link.hostname) || /\.(local|internal|localhost)$/.test(link.hostname)) return []
    return [{ id: data.id, title: data.title, url: link.href, host: link.hostname }]
  } catch {
    return []
  }
}))
</script>

<template>
  <nav v-if="documents.length" aria-label="知识库来源" class="sources">
    <a v-for="doc in documents" :key="doc.id" :href="doc.url" target="_blank" rel="noopener noreferrer">
      [资料 {{ doc.id }}] {{ doc.title }} · {{ doc.locator }} ↗
    </a>
  </nav>
  <nav v-if="sources.length" aria-label="网页来源" class="sources">
    <a v-for="source in sources" :key="source.id" :href="source.url" target="_blank" rel="noopener noreferrer">
      [网页 {{ source.id }}] {{ source.title }} <small>{{ source.host }} ↗</small>
    </a>
  </nav>
</template>

<style scoped>
.sources { display: grid; gap: 4px; margin-top: 10px; font-size: 13px; overflow-wrap: anywhere; }
a { color: #3154d2; text-decoration: none; }
a:hover, a:focus-visible { text-decoration: underline; }
small { color: #55637b; }
</style>
