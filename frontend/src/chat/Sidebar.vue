<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, errorMessage, post, type ModelInfo } from '../api'
import { groups, type ChatItem } from './catalog'
import Trash from './Trash.vue'

const props = defineProps<{ userId: string; active: string; disabled: boolean; models: ModelInfo[] }>()
const emit = defineEmits<{ open: [id: string]; removed: [ids: string[]]; bind: [id: string, alias: string] }>()
const items = ref<ChatItem[]>([])
const lists = computed(() => groups(items.value))
const view = ref('normal')
const folder = ref('')
const query = ref('')
const next = ref<string | null>(null)
const selected = ref<string[]>([])
const pending = ref(false)
const error = ref('')
const disabled = computed(() => pending.value || props.disabled)
let sequence = 0

async function load(more = false) {
  const request = ++sequence
  error.value = ''
  if (!more) {
    selected.value = []
    next.value = null
  }
  try {
    const { data } = await api.get('/conversations', { headers: { 'X-Workspace-User': props.userId },
      params: { view: view.value, q: query.value, folder: folder.value, cursor: more ? next.value : '' } })
    if (sequence !== request) return
    items.value = more ? [...items.value, ...data.items] : data.items ?? []
    next.value = data.next_cursor
  } catch (cause) {
    if (sequence === request) {
      error.value = errorMessage(cause)
      if (!more) items.value = []
    }
  }
}
watch([view, folder, query], () => load())
onMounted(() => load())
defineExpose({ reload: () => load() })

async function mutate(path: string, data?: unknown, removed: string[] = []) {
  if (disabled.value) return
  pending.value = true
  try {
    await post(`/conversations/${path}`, data, props.userId)
    if (removed.length) emit('removed', removed)
    await load()
    return true
  } catch (cause) {
    error.value = errorMessage(cause)
    return false
  } finally {
    pending.value = false
  }
}
function update(id: string, changes: Partial<ChatItem>) {
  return mutate(`${id}/update`, changes)
}
function rename(row: ChatItem, key: 'title' | 'folder') {
  const value = window.prompt(key === 'title' ? '重命名会话' : '移入文件夹（留空移出）', row[key] ?? '')?.trim()
  if (value !== undefined && (key === 'folder' || value)) update(row.id, { [key]: value })
}
async function bind(id: string, event: Event) {
  const alias = (event.target as HTMLSelectElement).value
  if (await update(id, { model_alias: alias })) emit('bind', id, alias)
}
function discard(ids: string[]) {
  if (window.confirm(`将 ${ids.length} 个会话移入回收站？30 天后清理，长期记忆保留。`)) {
    mutate('batch-trash', { ids }, ids)
  }
}
async function download(row: ChatItem, kind: string) {
  try {
    const response = await api.get(`/conversations/${row.id}/export/${kind}`, {
      headers: { 'X-Workspace-User': props.userId }, responseType: 'blob',
    })
    const url = URL.createObjectURL(response.data)
    const link = document.createElement('a')
    link.href = url
    link.download = `会话-${row.id.slice(0, 8)}.${kind}`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch { error.value = '导出失败，请检查会话权限和 PDF 字体配置' }
}
</script>

<template>
  <section class="catalog" aria-label="会话列表">
    <h2>历史会话</h2>
    <input v-model.trim="query" type="search" maxlength="100" aria-label="搜索会话" placeholder="搜索标题、消息" />
    <div class="filters">
      <select v-model="view" aria-label="会话分类">
        <option value="normal">普通会话</option><option value="favorites">收藏</option>
        <option value="archive">归档</option><option value="trash">回收站</option>
      </select>
      <input v-model.trim="folder" aria-label="筛选文件夹" placeholder="文件夹" maxlength="80" />
    </div>
    <p v-if="error" class="error">{{ error }} <button @click="load()">重新加载</button></p>
    <Trash v-if="view === 'trash'" :items="items" :disabled="disabled"
      @restore="mutate(`${$event}/restore`)" @empty="mutate('empty', { confirmed: true })" />
    <template v-else>
      <button v-if="selected.length" :disabled="disabled" aria-label="批量移入回收站" @click="discard([...selected])">
        移入回收站（{{ selected.length }}）
      </button>
      <p v-if="!items.length && !error" class="empty">暂无历史会话</p>
      <div v-for="group in lists" :key="group.label">
        <h3>{{ group.label }}</h3>
        <div v-for="row in group.items" :key="row.id" :data-chat="row.id" class="row" :class="{ active: active === row.id }">
          <input v-model="selected" type="checkbox" :value="row.id" :aria-label="`选择${row.title}`" />
          <button class="title" :disabled="disabled" :title="row.title" @click="emit('open', row.id)">{{ row.favorite ? '★ ' : '' }}{{ row.mode === 'multi' ? '协作 · ' : '' }}{{ row.title }}</button>
          <details>
            <summary aria-label="会话操作">···</summary>
            <fieldset :disabled="disabled">
              <button @click="rename(row, 'title')">重命名</button>
              <button @click="update(row.id, { pinned: !row.pinned })">{{ row.pinned ? '取消置顶' : '置顶' }}</button>
              <button aria-label="收藏会话" @click="update(row.id, { favorite: !row.favorite })">{{ row.favorite ? '取消收藏' : '收藏' }}</button>
              <button @click="update(row.id, { archived: !row.archived })">{{ row.archived ? '取消归档' : '归档' }}</button>
              <button @click="rename(row, 'folder')">文件夹：{{ row.folder || '未分类' }}</button>
              <select :value="row.model_alias ?? ''" aria-label="绑定模型" @change="bind(row.id, $event)">
                <option value="">不绑定模型</option>
                <option v-for="m in models" :key="m.alias" :value="m.alias" :disabled="!m.enabled">{{ m.label }}</option>
              </select>
              <button v-for="kind in ['md', 'pdf', 'json']" :key="kind" @click="download(row, kind)">{{ kind.toUpperCase() }}</button>
              <button class="error" @click="discard([row.id])">移入回收站</button>
            </fieldset>
          </details>
        </div>
      </div>
    </template>
    <button v-if="next" @click="load(true)">加载更多</button>
  </section>
</template>

<style scoped>
.catalog { font-size: 13px; padding-bottom: 20px; }
h2 { margin: 16px 0 8px; }
h3 { font-size: 12px; color: #67738a; font-weight: 500; margin: 16px 4px 5px; }
input:not([type=checkbox]), select { width: 100%; min-width: 0; padding: 7px; border: 1px solid #dce3ef; border-radius: 8px; background: white; color: inherit; }
.filters { display: flex; gap: 6px; margin: 6px 0; }
.row { display: grid; grid-template-columns: auto minmax(0, 1fr) 24px; align-items: center; border-radius: 9px; margin-bottom: 2px; }
.row.active { background: #e5ecff; color: #274bc6; }
.title { display: block; white-space: nowrap; text-align: left; overflow: hidden; text-overflow: ellipsis; }
details[open] { grid-column: 1/-1; background: white; border-radius: 8px; }
summary { cursor: pointer; list-style: none; font-weight: bold; text-align: center; }
fieldset { border: 0; padding: 4px; min-width: 0; }
fieldset button { padding: 6px; overflow-wrap: anywhere; }
.error { color: #a53737; }
</style>
