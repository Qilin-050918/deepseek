<script setup lang="ts">
import { computed, ref } from 'vue'
import { fileName, highlight } from './render'
const props = defineProps<{ code: string; language: string }>()
const folded = ref(false)
const notice = ref('')
const html = computed(() => highlight(props.code, props.language))
async function copy() {
  try { await navigator.clipboard.writeText(props.code); notice.value = '已复制' }
  catch { notice.value = '无法复制，请手动选择代码' }
}
function download() {
  const url = URL.createObjectURL(new Blob([props.code], { type: 'text/plain;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = fileName(props.language)
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>
<template>
  <div class="snippet">
    <div class="bar"><strong>{{ language || '文本' }}</strong><small role="status">{{ notice }}</small>
      <button :aria-label="folded ? '展开代码' : '折叠代码'" :aria-expanded="!folded" @click="folded = !folded">{{ folded ? '展开' : '折叠' }}</button>
      <button aria-label="复制代码" @click="copy">复制</button><button aria-label="下载代码" @click="download">下载</button>
    </div>
    <pre v-if="!folded"><code class="hljs" v-html="html"></code></pre>
  </div>
</template>
<style scoped>
.snippet { border-radius:12px; margin:12px 0; overflow:hidden; background:var(--code-bg,#152039); color:var(--code-fg,#edf3ff); font-size:14px }
.bar { display:flex; flex-wrap:wrap; align-items:center; gap:4px; background:#8595b526; padding:4px 10px; font-size:13px }
.bar strong { margin-right:auto; overflow-wrap:anywhere }
.bar button:hover { background:#8595b544 }
pre { overflow:auto; margin:0; padding:16px; white-space:pre; line-height:1.6; tab-size:4 }
:deep(.hljs-keyword), :deep(.hljs-built_in) { color:var(--code-key,#cab0ff) }
:deep(.hljs-string), :deep(.hljs-title) { color:var(--code-text,#8ae5c4) }
:deep(.hljs-number), :deep(.hljs-literal) { color:var(--code-num,#ffcd95) }
:deep(.hljs-comment) { opacity:.72 }
</style>
