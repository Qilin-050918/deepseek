<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import Preferences from '../settings/Preferences.vue'
import { usePreferences } from '../settings/store'
import Composer from './Composer.vue'
import { confirmRemoval } from './removal'
import Transcript from './Transcript.vue'
import TracePanel from '../runs/TracePanel.vue'
import { useRuns } from '../runs/store'
import { useRouter } from 'vue-router'
import { api, errorMessage, getHealth, post, previewModel, type Effort, type ModelInfo, type ModelPreview, type ModelSelection } from '../api'
import ModelPicker from './ModelPicker.vue'
import Memories from '../library/Memories.vue'
import Knowledge from '../library/Knowledge.vue'

const kb = ref('')
import { useSession } from '../auth/session'
import Sidebar from './Sidebar.vue'
import { restoreLast, type History, type Mode } from './catalog'
import { compareReady, canContinue, sideTurn, type Drawing, type Turn } from '../runs/types'
import Paint from '../library/Paint.vue'

const painting = ref<{ prompt: string; chat: string; temporary: boolean } | null>(null)

const memoriesOpen = ref(false)
const sidebar = ref<InstanceType<typeof Sidebar>>()
const models = ref<ModelInfo[]>([])
const nextMode = ref<Mode>('single')
const currentMode = ref<Mode>('single')
const bound = ref('')
const boundEffort = ref<Effort>()
const resetKey = ref(0)
const settingsOpen = ref(false)

const session = useSession()
const router = useRouter()
const pending = ref(false)
const error = ref('')

const statusText = { checking: '正在连接…', online: '服务已连接', offline: '无法连接后端' }
const connection = ref<keyof typeof statusText>('checking')

async function checkConnection() {
  connection.value = 'checking'
  try {
    await getHealth()
    connection.value = 'online'
  } catch {
    connection.value = 'offline'
  }
}
onMounted(checkConnection)


const historyOpen = ref(window.innerWidth >= 1000)
const traceOpen = ref(false)
const detail = ref<Turn>()
function details(turn: Turn) {
  detail.value = turn
  traceOpen.value = true
}
const selection = ref<ModelSelection | null>(null)
const preview = ref<ModelPreview | null>(null)
const noticeOpen = ref(false)
const checkingModel = ref(false)
const previewError = ref('')
const second = ref('')
const secondPreview = ref<ModelPreview | null>(null)
const accepted = ref(false)
watch(second, resetConsent)

function resetConsent() {
  noticeOpen.value = false
  preview.value = null
  secondPreview.value = null
  accepted.value = false
  previewError.value = ''
}

function selectModel(value: ModelSelection | null) {
  resetConsent()
  selection.value = value
  second.value = ''
}

async function confirmModel() {
  const chosen = selection.value
  if (!chosen || checkingModel.value) return
  checkingModel.value = true
  previewError.value = ''
  try {
    const other = second.value
    const result = await previewModel(chosen)
    const alternate = other ? await previewModel({alias:other,effort:chosen.effort}) : null
    if (other !== second.value) return
    // 预检可能比切换模型更慢，旧结果不能为新选项授权。
    if (chosen === selection.value && noticeOpen.value) {
      secondPreview.value = alternate
      preview.value = result
      noticeOpen.value = false
    }
  } catch (cause) {
    if (chosen === selection.value) previewError.value = errorMessage(cause)
  } finally {
    checkingModel.value = false
  }
}

const draft = ref('')
const input = ref<InstanceType<typeof Composer>>()
const runs = useRuns(session.user!.id)
watch(() => runs.current, () => { detail.value = undefined }, { flush:'sync' })
const activeMode = computed(() => runs.chatId ? currentMode.value : nextMode.value)
watch(nextMode, () => { if (!runs.chatId) resetConsent() })
const started = computed(() => runs.turns.length > 0)
const unlocked = computed(() => canContinue(runs.current))
const ready = computed(() => unlocked.value && (!second.value || (secondPreview.value?.answer === second.value &&
  compareReady(selection.value?.alias ?? '', second.value, accepted.value))) && !!preview.value && !pending.value && !runs.busy && !noticeOpen.value && !checkingModel.value)

const owner = session.user!.id
const {prefs,theme,save,hydrate,warning} = usePreferences(owner)
function applyPanel() { traceOpen.value = window.innerWidth >= 1180 && prefs.value.trace_open }
function resize() {
  if (window.innerWidth < 1180) traceOpen.value = false
  if (window.innerWidth < 1000) historyOpen.value = false
}
onMounted(() => window.addEventListener('resize', resize))
onUnmounted(() => window.removeEventListener('resize', resize))
const lastKey = `last-chat:${owner}`

async function load(id: string): Promise<History> {
  const { data } = await api.get<History>(`/conversations/${encodeURIComponent(id)}/history`, {
    headers: { 'X-Workspace-User': owner },
  })
  if (data.id !== id || !Array.isArray(data.turns)) throw new Error('会话记录无效')
  return data
}

function display(data: History) {
  if (runs.chatId !== data.id) {
    resetKey.value++
    draft.value = ''
  }
  currentMode.value = data.mode ?? 'single'
  runs.loadHistory(data.id, data.turns, data.head_id)
  bound.value = data.model_alias ?? ''
  boundEffort.value = data.effort ?? undefined
  kb.value = data.kb_id ?? ''
  localStorage.setItem(lastKey, data.id)
  error.value = ''
}

let waitingForRestore = false
async function restorePath() {
  const last = runs.chatId || localStorage.getItem(lastKey)
  const data = await restoreLast(last, load)
  if (!data) {
    localStorage.removeItem(lastKey)
    runs.selectChat('')
    return
  }
  const incomplete = runs.turns.filter(t => t.status !== 'completed')
  display(data)
  // 待采用组沿用父轮 head_id，不能覆盖父轮的位置或让失败尝试排在其后。
  const positions = new Map<string | null, number>([[null,0]])
  data.turns.forEach((row,i) => {
    if (row.head_id && canContinue(row)) positions.set(row.head_id,i+1)
  })
  for (const turn of incomplete.reverse()) {
    const position = positions.get(turn.input.parent_id)
    if (position !== undefined) runs.turns.splice(position, 0, turn)
  }
}
watch(() => runs.busy, busy => {
  if (!busy && waitingForRestore) {
    waitingForRestore = false
    if (runs.chatId) void navigate(restorePath)
  }
})
onMounted(async () => {
  pending.value = true
  try {
    await Promise.all([runs.restore(), hydrate()])
    applyPanel()
    if (runs.busy) waitingForRestore = true
    else await restorePath()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
})

async function navigate(action: () => Promise<void>) {
  if (pending.value || runs.busy || runs.temporary) return
  pending.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}
function openChat(id: string) {
  return navigate(async () => display(await load(id)))
}
function fork(turn: Turn, edit: boolean, mode: Mode) {
  return navigate(async () => {
    const result = await post<{ id: string; draft_files?: { id: string; name: string }[] }>(`/conversations/${runs.chatId}/fork`, {
      at_id: edit ? turn.question_id : turn.head_id, edit, mode,
    }, owner)
    display(await load(result.id))
    if (edit) {
      draft.value = turn.input.text
      await nextTick()
      input.value?.restore(result.draft_files ?? [])
    }
    await sidebar.value?.reload()
    input.value?.focus()
  })
}
function selectVersion(id: string) {
  return navigate(async () => {
    await post(`/conversations/${runs.chatId}/select`, { version_id: id }, owner)
    display(await load(runs.chatId))
  })
}
function removePath(id: string) {
  return navigate(async () => {
    const path = `/conversations/${runs.chatId}/remove-path`
    if (!await confirmRemoval(id, data => post(path, data, owner))) return
    display(await load(runs.chatId))
  })
}
function removed(ids: string[]) {
  if (ids.includes(runs.chatId)) {
    runs.selectChat('')
    localStorage.removeItem(lastKey)
    draft.value = bound.value = kb.value = ''
  }
  session.chats = session.chats.filter(chat => !ids.includes(chat.id))
}
function bind(id: string, alias: string) {
  if (id === runs.chatId) {
    bound.value = alias
    boundEffort.value = undefined
    resetKey.value++
  }
}
function pinSelection() {
  const chosen = selection.value
  if (!chosen || !runs.chatId) return
  return navigate(async () => {
    await post(`/conversations/${runs.chatId}/update`, {model_alias:chosen.alias,effort:chosen.effort},owner)
    bound.value = chosen.alias
    boundEffort.value = chosen.effort
    await sidebar.value?.reload()
  })
}

async function adopt(cid: string) {
  if (pending.value || runs.busy) return
  pending.value = true
  try {
    await runs.adopt(cid)
    detail.value = undefined
    if (!runs.temporary) display(await load(runs.chatId))
  } catch (cause) { error.value = errorMessage(cause) }
  finally { pending.value = false }
}
const traceTurn = computed(() => {
  const turn = runs.current
  const side = turn?.candidates?.find(c => c.id === (turn.adopted_id ?? turn.candidates?.[0].id))
  return detail.value ?? (turn && side ? sideTurn(turn,side) : turn)
})
async function send(retry = false, regenerate = false, ids: string[] = [], vision = false, resume = false) {
  const text = retry ? runs.current?.input.text : draft.value
  const chosen = selection.value
  if (!ready.value || !text?.trim() || !chosen) return
  pending.value = true
  error.value = ''
  try {
    if (!runs.chatId) {
      await session.createChat(nextMode.value)
      runs.selectChat(session.chats[0].id)
      currentMode.value = nextMode.value
    }
    // 创建会话期间切换了选项时，必须重新确认。
    if (chosen !== selection.value || !preview.value || (retry && second.value)) return
    const other = second.value
    accepted.value = false
    if (!retry && draft.value === text) draft.value = ''
    const regenerateId = regenerate ? runs.headId : retry ? runs.current?.input.regenerate_id : undefined
    await runs.send(runs.chatId, {
      request_id: crypto.randomUUID(), text, parent_id: runs.headId,
      continue_id: resume ? runs.current?.id : undefined,
      regenerate_id: regenerateId ?? undefined,
      attachment_ids: retry ? runs.current?.input.attachment_ids : ids,
      kb_id: kb.value || null,
      vision_confirmed: !retry && vision,
      compare_confirmed: other ? true : undefined,
      models: other ? [chosen.alias, other] : [chosen.alias], effort: chosen.effort, confirmed: true,
    })
    if (!retry && runs.current?.id) input.value?.clear()
    if (!runs.temporary && runs.current?.id) {
      localStorage.setItem(lastKey, runs.chatId)
      if (regenerateId && runs.current.status === 'completed') display(await load(runs.chatId))
      await sidebar.value?.reload()
    }
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}

watch(() => [runs.chatId, runs.temporary], () => { painting.value = null }, { flush: 'sync' })
function openPaint(text: string) {
  if (unlocked.value && !pending.value && !runs.busy) painting.value = { prompt: text, chat: runs.chatId, temporary: runs.temporary }
}
async function draw(payload: Drawing) {
  if (!painting.value || pending.value || runs.busy || painting.value.chat !== runs.chatId ||
      painting.value.temporary !== runs.temporary) return
  painting.value = null
  pending.value = true
  error.value = ''
  try {
    if (!runs.chatId) {
      await session.createChat(nextMode.value)
      runs.selectChat(session.chats[0].id)
      currentMode.value = nextMode.value
    }
    await runs.send(runs.chatId, { ...payload, request_id: crypto.randomUUID(), parent_id: runs.headId,
      effort: 'auto', confirmed: true })
    if (runs.current?.id && !runs.temporary) {
      localStorage.setItem(lastKey, runs.chatId)
      await sidebar.value?.reload()
    }
  } catch (cause) { error.value = errorMessage(cause) }
  finally { pending.value = false }
}

async function toggleTemporary() {
  if (pending.value || (runs.busy && !runs.error)) return
  pending.value = true
  error.value = ''
  try {
    if (runs.temporary) {
      await post(`/conversations/${runs.chatId}/close`, undefined, session.user!.id)
      runs.selectChat('')
    } else {
      const chat = await post<{ id: string }>('/conversations', { temporary: true, mode: nextMode.value }, session.user!.id)
      currentMode.value = nextMode.value
      runs.selectChat(chat.id, true)
    }
    resetKey.value++
    boundEffort.value = undefined
    bound.value = second.value = ''
    kb.value = ''
    draft.value = ''
    resetConsent()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}

async function newChat() {
  if (runs.temporary) return toggleTemporary()
  if (pending.value || (runs.busy && !runs.error)) return
  pending.value = true
  error.value = ''
  try {
    await session.createChat(nextMode.value)
    runs.selectChat(session.chats[0].id)
    currentMode.value = nextMode.value
    localStorage.setItem(lastKey, runs.chatId)
    resetKey.value++
    boundEffort.value = undefined
    bound.value = kb.value = ''
    draft.value = ''
    input.value?.focus()
    await sidebar.value?.reload()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}

async function logout() {
  pending.value = true
  error.value = ''
  try {
    await session.logout()
    runs.selectChat('')
    await router.replace('/login')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="workspace" :data-theme="theme" :data-layout="prefs.layout" :data-code="prefs.code_theme" :data-accent="prefs.accent"
       :style="{'--font-size':prefs.font_size+'px','--width':prefs.width+'px'}">
    <Preferences v-if="settingsOpen" :current="prefs" :models="models" :save="save" @close="settingsOpen=false" @saved="settingsOpen=false; applyPanel()" />
    <svg width="0" height="0" aria-hidden="true" class="symbols">
      <symbol id="boat" viewBox="0 0 64 64">
        <path fill="#85c7ff" d="M9 35 33 5l-5 31Z" />
        <path fill="#437aff" d="m36 7 18 26-22 3Z" />
        <path fill="#274bd8" d="M2 39 62 36 48 53H19Z" />
        <path fill="#5e96ff" d="m2 39 60-3-33 9Z" />
        <path fill="none" stroke="#4485ff" stroke-width="3" stroke-linecap="round" d="M13 57q9-3 19 0t19 0" />
      </symbol>
    </svg>
    <aside :inert="!!painting || settingsOpen" v-if="historyOpen" id="history" aria-label="历史会话">
      <div class="brand">
        <svg aria-hidden="true"><use href="#boat" /></svg>知舟
      </div>
      <label class="mode-choice">新会话模式
        <select v-model="nextMode" aria-label="新会话模式" :disabled="pending || runs.busy || runs.temporary">
          <option value="single">单智能体</option><option value="multi">多智能体</option>
        </select>
      </label>
      <button class="new-chat" aria-label="新建对话" :disabled="pending" @click="newChat">
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14M12 5v14" /></svg>
        新建对话
      </button>
      <button aria-label="AI 绘画" :disabled="pending || runs.busy" @click="openPaint('')">AI 绘画</button>
      <button v-if="!runs.temporary" aria-label="长期记忆" @click="memoriesOpen = true">长期记忆</button>
      <Sidebar v-if="!runs.temporary" ref="sidebar" :user-id="owner" :active="runs.chatId" :models="models"
               :disabled="pending || runs.busy" @open="openChat" @removed="removed" @bind="bind" />
    </aside>
    <main :inert="!!painting || settingsOpen">
      <header>
        <button aria-label="切换历史栏" title="切换历史栏" aria-controls="history"
                :aria-expanded="historyOpen" @click="historyOpen = !historyOpen">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" />
          </svg>
        </button>
        <strong aria-label="当前模式">{{ activeMode === 'multi' ? '多智能体' : '单智能体' }}</strong>
        <button :disabled="pending" :aria-label="runs.temporary ? '关闭临时对话' : '临时对话'" @click="toggleTemporary">
          {{ runs.temporary ? '关闭临时对话' : '临时对话' }}
        </button>
        <div class="connection" :class="connection" role="status">
          {{ statusText[connection] }}
          <button v-if="connection === 'offline'" aria-label="重试" @click="checkConnection">重试</button>
          <button v-else aria-label="检查连接" title="检查连接" :disabled="connection === 'checking'" @click="checkConnection">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M20 10a8 8 0 1 0-1 6M20 4v6h-6" />
            </svg>
          </button>
        </div>
        <button class="trace-toggle" aria-controls="trace" :aria-expanded="traceOpen" @click="traceOpen = !traceOpen">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="6" cy="6" r="2.5" /><circle cx="18" cy="18" r="2.5" />
            <path d="M6 9v6a3 3 0 0 0 3 3h6M12 6h8m-4-4 4 4-4 4" />
          </svg>
          执行过程
        </button>
        <button :disabled="pending" aria-label="个人设置" @click="settingsOpen=true">设置</button>
        <span class="username" :title="session.user?.username">{{ session.user?.username }}</span>
        <button aria-label="退出登录" :disabled="pending" @click="logout">退出登录</button>
      </header>
      <p role="status" v-if="warning">{{ warning }}</p>
      <p v-if="runs.temporary" role="status" class="model-note">临时对话不保存到历史，刷新后不恢复，空闲 30 分钟自动清理。</p>
      <div v-if="error || runs.error" role="alert">
        {{ error || runs.error }}
        <button v-if="runs.error" aria-label="重新查询" @click="runs.restore()">重新查询</button>
      </div>
      <Transcript :mode="activeMode" :auto-scroll="prefs.auto_scroll" :key="runs.chatId" :user-id="owner" :chat-id="runs.chatId" @details="details" @resume="send(true,false,[],false,true)"
                  v-if="started" :turns="runs.turns" :can-retry="ready && !second" @adopt="adopt" :busy="pending || runs.busy"
                  :temporary="runs.temporary" @retry="send(true)" @regenerate="send(true, true)"
                  @paint="openPaint" @fork="fork" @select="selectVersion" @remove="removePath" />
      <section :class="started ? 'bottom' : 'welcome'" :data-position="started ? 'bottom' : 'center'" aria-label="消息输入区">
        <template v-if="!started">
        <svg class="illustration" viewBox="0 0 200 84" aria-hidden="true">
          <path fill="#eef5ff" d="M31 66a70 56 0 0 1 138 0Z" />
          <circle fill="#ffd98e" cx="131" cy="28" r="10" />
          <path stroke="#abc9fb" fill="none" stroke-linecap="round" stroke-width="2" d="M10 65h46m-16 7h22m77-7h51m-55 7h31M48 24q5-1 8 4 2-5 8-5m-1-10q3-1 5 2 2-3 5-3" />
          <use href="#boat" x="61" y="4" width="78" height="78" />
        </svg>
        <h1 id="greeting">你好，我是<span>知舟</span></h1>
        <p>今天想聊点什么？</p>
        </template>
        <Composer ref="input" :shortcut="prefs.shortcut" v-model="draft" :ready="ready && !!draft.trim()"
                  :running="runs.current?.status === 'running'" :can-stop="!!runs.current?.id"
                  :stopping="runs.stopping" :user-id="owner" :chat-id="runs.chatId"
                  :vision-model="preview?.vision_model" @send="(ids, vision) => send(false, false, ids, vision)" @stop="runs.stop()">
          <button class="paint-link" aria-label="生图" :disabled="pending || runs.busy" @click="openPaint(draft)">生图</button>
          <Knowledge :key="runs.chatId" v-model="kb" :user-id="owner" :chat-id="runs.chatId"
                     :temporary="runs.temporary" :disabled="pending || runs.busy" />
          <select v-if="models.filter(m=>m.enabled).length>1 && selection" v-model="second" aria-label="对比模型" :disabled="pending || runs.busy">
            <option value="">单模型</option>
            <option v-for="m in models.filter(m=>m.enabled && m.alias!==selection?.alias)" :key="m.alias" :value="m.alias">对比 {{ m.label }}</option>
          </select>
          <button v-if="runs.chatId && !runs.temporary && selection && !second" :disabled="pending || runs.busy" @click="pinSelection">
            {{ bound===selection.alias && boundEffort===selection.effort ? '已固定模型和档位' : '固定到本会话' }}
          </button>
          <ModelPicker :bound="bound" :bound-effort="boundEffort" :reset-key="resetKey" :default-model="prefs.default_model" :default-effort="prefs.effort" @loaded="models = $event" @change="selectModel" />
        </Composer>
        <div class="model-note">
          <label v-if="second && secondPreview"><input type="checkbox" v-model="accepted">确认本轮两路调用，分别计费（{{ secondPreview.answer }}<template v-if="activeMode === 'single'"> · 决策 {{ secondPreview.router }}</template>）</label>
          <span id="draft-note">{{ preview ? (prefs.shortcut==='enter' ? 'Enter 发送 · Shift + Enter 换行' : 'Ctrl + Enter 发送') : selection ? '发送前请先确认调用说明' : '当前仅可编辑草稿，暂不发送消息' }}</span>
          <button type="button" aria-controls="model-notice" :aria-expanded="noticeOpen"
                  :disabled="checkingModel" @click="noticeOpen = !noticeOpen">调用说明</button>
          <span v-if="preview" role="status">
            回答：{{ preview.answer }}
            <template v-if="activeMode === 'multi'"> · 同一模型负责规划与专项生成</template>
            <template v-else-if="preview.alternate_router"> · 自动档工具决策：{{ preview.router }} 或 {{ preview.alternate_router }}</template>
            <template v-else-if="preview.router !== preview.answer"> · 工具决策：{{ preview.router }}</template>
          </span>
        </div>
        <div v-if="noticeOpen" id="model-notice">
          <strong>外部模型调用说明</strong>
          <p v-if="activeMode === 'multi'">主管可拆分任务并调用专项智能体，同一候选共用 6 次工具与 12 次生成上限，可能产生多次费用。绘图仍须单独确认。</p>
          <p v-if="second">对比将把相同上下文交给两个模型，每路独立调用、独立计费。仅支持文本回答。</p>
          <p>实际发送消息时，后端会将问题和必要的对话上下文发给硅基流动，可能按模型和用量产生费用。请勿输入密码、密钥或其他敏感信息。</p>
          <p>普通对话可按需读取你主动保存的记忆，相关内容会随上下文发给模型。记忆索引在本机计算，临时对话不读写长期记忆。</p>
          <p>附件和知识库索引在本机处理。发送后，附件原文或相关节选、所选库命中的片段会随问题发给模型。临时会话也适用。</p>
          <p>助手可能多次调用模型，并自主使用 Tavily 搜索。搜索仅发送筛选后的公开关键词，不发送历史和附件，可能另行计费。</p>
          <p>本次只在本地预检模型和思考档位，不发送草稿，不产生模型费用。切换选项后需要重新确认。</p>
          <span v-if="previewError" role="alert">{{ previewError }}</span>
          <div>
            <button type="button" aria-label="暂不使用" :disabled="checkingModel" @click="resetConsent">暂不使用</button>
            <button type="button" aria-label="确认并预检" :disabled="!selection || checkingModel" @click="confirmModel">
              {{ checkingModel ? '预检中…' : '确认并预检' }}
            </button>
          </div>
        </div>
      </section>
    </main>
    <Paint v-if="painting" :user-id="owner" :prompt="painting.prompt" :temporary="painting.temporary"
           @close="painting = null" @generate="draw" />
    <Memories v-if="memoriesOpen && session.user && !runs.temporary" :user-id="session.user.id" @close="memoriesOpen = false" />
    <TracePanel :inert="!!painting || settingsOpen" v-if="traceOpen" :turn="traceTurn" />
  </div>
</template>

<style scoped lang="scss">
.mode-choice { display:flex; align-items:center; justify-content:space-between; gap:5px; margin:0 0 10px; font-size:13px; color:var(--muted) }
.mode-choice select { border:1px solid var(--line); padding:6px; color:var(--ink); background:var(--surface); border-radius:8px; font:inherit }
.bottom { width: min(var(--width), 92%); margin: 0 auto 20px; max-height: 64vh; overflow-y: auto; padding: 6px; }
.model-note {
  margin-top: 10px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  color: #69758b;
  gap: 8px;
  font-size: 13px;
  button { color: #365fee; padding: 3px 6px; }
}
#model-notice {
  padding: 16px 20px;
  background: #f3f6ff;
  border-radius: 14px;
  text-align: left;
  margin-top: 10px;
  p { margin: 6px 0; font-size: 14px; color: #475674; }
  div { display: flex; justify-content: flex-end; gap: 8px; }
  button { font-size: 14px; padding: 6px 12px; }
  button:last-child { background: #365fee; color: white; }
  button:disabled { opacity: .5; cursor: not-allowed; }
}
</style>
