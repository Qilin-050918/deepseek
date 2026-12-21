<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, errorMessage, post, requestHeaders } from '../api'
import Uploads from './Uploads.vue'

interface Doc { id: string; file_id: string; name: string; version: number; status: 'indexing' | 'ready' | 'failed' }
interface Library { id: string; name: string; ready: boolean; documents: Doc[] }
const props = defineProps<{ userId: string; chatId: string; temporary: boolean; disabled?: boolean }>()
const selected = defineModel<string>({ required: true })
const libraries = ref<Library[]>([])
const ready = computed(() => libraries.value.filter(k => k.ready))
const open = ref(false)
const busy = ref(false)
const error = ref('')
const name = ref('')
const target = ref('')
const usage = ref('')
const uploads = ref<InstanceType<typeof Uploads>>()
const base = '/knowledge-bases'
const labels = { ready: '就绪', indexing: '构建中', failed: '构建失败' }

async function load() {
  const { data } = await api.get(base, { headers: { 'X-Workspace-User': props.userId } })
  libraries.value = data.items ?? []
  usage.value = `${(data.used / 1e6).toFixed(2)} / ${data.quota / 1e6} MB`
  if (!ready.value.some(k => k.id === selected.value)) selected.value = ''
  if (!libraries.value.some(k => k.id === target.value)) target.value = libraries.value[0]?.id ?? ''
}
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await action() }
  catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
const loaded = ref(false)
function refresh() {
  return run(async () => { await load(); loaded.value = true })
}
watch(selected, id => { if (id && !loaded.value) void refresh() }, { immediate: true })
async function choose(event: Event) {
  const input = event.target as HTMLSelectElement
  const key = input.value
  input.value = selected.value
  await run(async () => {
    if (props.chatId) await post(`/conversations/${props.chatId}/knowledge`, { kb_id: key || null }, props.userId)
    selected.value = key
  })
}
function save(kb?: Library) {
  const value = kb ? window.prompt('知识库名称', kb.name) : name.value
  if (!value?.trim()) return
  void run(async () => {
    const result = await post<{ id: string }>(kb ? `${base}/${kb.id}` : base, { name: value.trim() }, props.userId)
    if (!kb) { name.value = ''; target.value = result.id }
    await load()
  })
}
function remove(kb: Library, doc?: Doc) {
  if (!window.confirm(`确定删除「${doc?.name ?? kb.name}」？删除后将立即停止检索。`)) return
  void run(async () => {
    await post(`${base}/${kb.id}${doc ? `/documents/${doc.id}` : ''}/delete`, { confirmed: true }, props.userId)
    await load()
  })
}
function index(kb: string, doc?: Doc) {
  void run(async () => {
    const path = `${base}/${kb}/documents`
    const headers = { ...await requestHeaders(), 'X-Workspace-User': props.userId }
    const config = { headers, timeout: 120000 }
    try {
      if (doc) await api.post(`${path}/${doc.id}/retry`, undefined, config)
      else {
        for (const file_id of uploads.value?.ids ?? []) {
          await api.post(path, { file_id }, config)
          uploads.value?.removeReady(file_id)
        }
      }
    } finally { await load() }
  })
}
</script>

<template>
  <button v-if="!loaded" aria-label="加载知识库" :disabled="busy || disabled" @click="refresh">{{ busy ? '加载中…' : '选择知识库' }}</button>
  <select v-else aria-label="选择知识库" :disabled="busy || disabled" :value="selected" @change="choose">
    <option value="">不使用知识库</option>
    <option v-for="kb in ready" :key="kb.id" :value="kb.id">{{ kb.name }}</option>
  </select>
  <button v-if="!temporary" :disabled="disabled || busy" aria-label="管理知识库" @click="open = true; if (!loaded) refresh()">管理知识库</button>
  <small v-if="error && !open" role="alert">{{ error }}</small>
  <Teleport to="body" :disabled="!open">
    <div v-if="open" class="shade" @click.self="open = false">
      <section class="knowledge" role="dialog" aria-modal="true" aria-label="个人知识库" @keydown.esc="open = false">
        <header><strong>个人知识库</strong><span>{{ usage }}</span><button @click="open = false">关闭</button></header>
        <p>入库后可跨会话检索。附件不会自动入库，删除资料不修改已有对话。</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-if="busy" role="status">处理中…</p>
        <fieldset :disabled="busy">
          <input v-model="name" maxlength="100" placeholder="知识库名称" @keyup.enter="save()">
          <button @click="save()">新建知识库</button><button @click="run(load)">刷新</button>
          <div v-if="libraries.length" class="add">
            <select v-model="target" aria-label="入库目标">
              <option v-for="kb in libraries" :key="kb.id" :value="kb.id">{{ kb.name }}</option>
            </select>
            <Uploads ref="uploads" :user-id="userId" :disabled="busy" />
            <button :disabled="!target || !uploads?.ids.length || uploads?.blocked" @click="index(target)">确认入库</button>
          </div>
          <article v-for="kb in libraries" :key="kb.id">
            <strong>{{ kb.name }}</strong>
            <button @click="save(kb)">改名</button><button @click="remove(kb)">删除库</button>
            <p v-if="!kb.documents.length">暂无文档</p>
            <div v-for="doc in kb.documents" :key="doc.id">
              <a :href="`/api/files/${doc.file_id}/download`">{{ doc.name }}</a> · {{ labels[doc.status] }}
              <span v-if="doc.version"> · 生效版本 {{ doc.version }}</span>
              <button v-if="doc.status !== 'indexing'" :aria-label="`重试 ${doc.name}`" @click="index(kb.id, doc)">
                {{ doc.status === 'failed' ? '重试' : '重建索引' }}
              </button>
              <button @click="remove(kb, doc)">删除文档</button>
            </div>
          </article>
        </fieldset>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
select { max-width:160px; padding:6px; border:1px solid #dae1ec; border-radius:8px; background:white }
.shade { position:fixed; inset:0; background:#13213a55; display:grid; place-items:center; z-index:100 }
.knowledge { width:min(680px,90vw); max-height:80vh; overflow:auto; padding:24px; background:white; border-radius:18px; color:#253653 }
.knowledge header, .add { display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap }
.knowledge p { color:#516080; font-size:14px }
.knowledge [role=alert] { color:#b32e24 }
.knowledge fieldset { border:0; padding:0; min-width:0 }
.knowledge input, .knowledge button { padding:7px 10px; border-radius:8px; margin:4px; border:1px solid #dae1ec }
.knowledge button { background:#f2f6ff; color:#284eba }
.knowledge article, .add { margin-top:12px; padding-top:12px; border-top:1px solid #dbe3ef; overflow-wrap:anywhere }
</style>
