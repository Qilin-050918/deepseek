<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { api, errorMessage, post, requestHeaders } from '../api'

const props = defineProps<{ userId: string; chatId?: string; disabled?: boolean }>()
const labels = { queued: '排队中', running: '处理中', ready: '就绪', failed: '失败', cancelled: '已取消' }
interface Item { id: string; name: string; status: keyof typeof labels; error?: string }
const rows = ref<Item[]>([])
const busy = ref(false)
const error = ref('')
const picker = ref<HTMLInputElement>()
const ids = computed(() => rows.value.filter(row => row.status === 'ready').map(row => row.id))
const pictures = computed(() => rows.value.filter(row => /\.(png|jpe?g|webp)$/i.test(row.name)).map(row => row.id))
const blocked = computed(() => busy.value || ids.value.length !== rows.value.length)
let timer: ReturnType<typeof setTimeout> | undefined
let closed = false
onUnmounted(() => { closed = true; clearTimeout(timer) })
const processing = (row: Item) => ['queued', 'running'].includes(row.status)

function poll() {
  if (closed || timer || !rows.value.some(processing)) return
  timer = setTimeout(async () => {
    try {
      for (const row of rows.value.filter(processing)) {
        const { data } = await api.get<Item>(`/files/${row.id}`, { headers: { 'X-Workspace-User': props.userId } })
        Object.assign(row, data)
      }
    } catch (cause) { error.value = errorMessage(cause) }
    timer = undefined
    poll()
  }, 600)
}

async function add(files: FileList | null) {
  if (!files?.length || busy.value || props.disabled) return
  error.value = ''
  if (files.length + rows.value.length > 10) { error.value = '每次最多 10 个附件'; return }
  const body = new FormData()
  for (const file of Array.from(files)) body.append('files', file)
  if (picker.value) picker.value.value = ''
  busy.value = true
  try {
    let frameModel: string | undefined
    const videos = body.getAll('files').filter(item => item instanceof File && /\.(mp4|mov)$/i.test(item.name))
    if (videos.length) {
      const { data } = await api.get<{ model?: string }>('/files/frame-model', { headers: { 'X-Workspace-User': props.userId } })
      if (closed) return
      if (data.model && window.confirm(`是否将本次 ${videos.length} 个视频的采样画面发给硅基流动 ${data.model}？每个视频最多 12 帧、调用一次，可能计费。取消则只在本机转写、识字和统计颜色。`)) {
        frameModel = data.model
      }
    }
    const { data } = await api.post<{ items: Item[] }>('/files', body, {
      params: { chat_id: props.chatId || undefined, frame_model: frameModel }, timeout: 120000,
      headers: { ...await requestHeaders(), 'X-Workspace-User': props.userId },
    })
    rows.value.push(...data.items)
    poll()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
function paste(event: ClipboardEvent) {
  if (event.clipboardData?.files.length) { event.preventDefault(); void add(event.clipboardData.files) }
}
async function change(row: Item, retry: boolean) {
  error.value = ''
  try {
    if (retry) {
      Object.assign(row, await post<Item>(`/files/${row.id}/retry`, undefined, props.userId))
      poll()
    } else {
      if (processing(row)) await post(`/files/${row.id}/cancel`, undefined, props.userId)
      rows.value = rows.value.filter(item => item.id !== row.id)
    }
  } catch (cause) { error.value = errorMessage(cause) }
}
function clear() { rows.value = []; error.value = '' }
function removeReady(id: string) { rows.value = rows.value.filter(row => row.id !== id) }
function restore(files: { id: string; name: string }[]) {
  rows.value = files.map(file => ({ ...file, status: 'ready' }))
}
defineExpose({ paste, ids, pictures, blocked, clear, removeReady, restore })
</script>

<template>
  <div class="uploads">
    <input ref="picker" type="file" multiple hidden @change="add(picker?.files ?? null)">
    <button :disabled="disabled || busy" @click="picker?.click()">{{ busy ? '上传中…' : '＋ 添加文件' }}</button>
    <span v-for="row in rows" :key="row.id">
      {{ row.name }} · {{ labels[row.status] }}
      <template v-if="row.status === 'ready'">
        <a :href="`/api/files/${row.id}/preview`" target="_blank" rel="noopener">预览</a>
        <a :href="`/api/files/${row.id}/download`">下载</a>
      </template>
      <template v-if="row.status === 'failed'">
        {{ row.error }} <button :aria-label="`重试 ${row.name}`" @click="change(row, true)">重试</button>
      </template>
      <button :aria-label="`移除 ${row.name}`" @click="change(row, false)">{{ processing(row) ? '取消' : '×' }}</button>
    </span>
    <small v-if="error" role="alert">{{ error }}</small>
  </div>
</template>

<style scoped>
.uploads { display:flex; flex-wrap:wrap; align-items:center; gap:6px; max-height:132px; overflow:auto; font-size:13px }
.uploads span { background:#eff4ff; border-radius:8px; padding:5px; overflow-wrap:anywhere }
.uploads a, .uploads button { padding:4px 6px; color:#264cc0; text-decoration:none }
.uploads small { color:#b32e24 }
</style>
