<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Composer from './Composer.vue'
import Transcript from './Transcript.vue'
import TracePanel from '../runs/TracePanel.vue'
import { useRuns } from '../runs/store'
import { useRouter } from 'vue-router'
import { errorMessage, getHealth, post, previewModel, type ModelPreview, type ModelSelection } from '../api'
import ModelPicker from './ModelPicker.vue'
import Memories from '../library/Memories.vue'
import { useSession } from '../auth/session'

const memoriesOpen = ref(false)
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
const selection = ref<ModelSelection | null>(null)
const preview = ref<ModelPreview | null>(null)
const noticeOpen = ref(false)
const checkingModel = ref(false)
const previewError = ref('')

function resetConsent() {
  noticeOpen.value = false
  preview.value = null
  previewError.value = ''
}

function selectModel(value: ModelSelection | null) {
  resetConsent()
  selection.value = value
}

async function confirmModel() {
  const chosen = selection.value
  if (!chosen || checkingModel.value) return
  checkingModel.value = true
  previewError.value = ''
  try {
    const result = await previewModel(chosen)
    // 预检可能比切换模型更慢，旧结果不能为新选项授权。
    if (chosen === selection.value && noticeOpen.value) {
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
const started = computed(() => runs.turns.length > 0)
const ready = computed(() => !!preview.value && !pending.value && !runs.busy && !noticeOpen.value && !checkingModel.value)

onMounted(async () => {
  await runs.restore()
  if (runs.chatId && !session.chats.some(chat => chat.id === runs.chatId)) {
    session.chats.unshift({ id: runs.chatId })
  }
})

async function send(retry = false) {
  const text = retry ? runs.current?.input.text : draft.value
  const chosen = selection.value
  if (!ready.value || !text?.trim() || !chosen) return
  pending.value = true
  error.value = ''
  try {
    if (!runs.chatId) {
      await session.createChat()
      runs.selectChat(session.chats[0].id)
    }
    // 创建会话期间切换了选项时，必须重新确认。
    if (chosen !== selection.value || !preview.value) return
    if (!retry && draft.value === text) draft.value = ''
    await runs.send(runs.chatId, {
      request_id: crypto.randomUUID(), text, parent_id: runs.headId,
      models: [chosen.alias], effort: chosen.effort, confirmed: true,
    })
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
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
      const chat = await post<{ id: string }>('/conversations', { temporary: true }, session.user!.id)
      runs.selectChat(chat.id, true)
    }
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
    await session.createChat()
    runs.selectChat(session.chats[0].id)
    draft.value = ''
    input.value?.focus()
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
  <div class="workspace">
    <svg width="0" height="0" aria-hidden="true" class="symbols">
      <symbol id="boat" viewBox="0 0 64 64">
        <path fill="#85c7ff" d="M9 35 33 5l-5 31Z" />
        <path fill="#437aff" d="m36 7 18 26-22 3Z" />
        <path fill="#274bd8" d="M2 39 62 36 48 53H19Z" />
        <path fill="#5e96ff" d="m2 39 60-3-33 9Z" />
        <path fill="none" stroke="#4485ff" stroke-width="3" stroke-linecap="round" d="M13 57q9-3 19 0t19 0" />
      </symbol>
    </svg>
    <aside v-if="historyOpen" id="history" aria-label="历史会话">
      <div class="brand">
        <svg aria-hidden="true"><use href="#boat" /></svg>知舟
      </div>
      <button class="new-chat" aria-label="新建对话" :disabled="pending" @click="newChat">
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14M12 5v14" /></svg>
        新建对话
      </button>
      <button v-if="!runs.temporary" aria-label="长期记忆" @click="memoriesOpen = true">长期记忆</button>
      <h2>历史会话</h2>
      <p v-if="!session.chats.length" class="empty">暂无历史会话</p>
      <ul v-else class="chats">
        <li v-for="chat in session.chats" :key="chat.id">新对话 · {{ chat.id.slice(0, 8) }}</li>
      </ul>
    </aside>
    <main>
      <header>
        <button aria-label="切换历史栏" title="切换历史栏" aria-controls="history"
                :aria-expanded="historyOpen" @click="historyOpen = !historyOpen">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" />
          </svg>
        </button>
        <strong>{{ runs.temporary ? '临时对话' : '新对话' }}</strong>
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
        <span class="username" :title="session.user?.username">{{ session.user?.username }}</span>
        <button aria-label="退出登录" :disabled="pending" @click="logout">退出登录</button>
      </header>
      <p v-if="runs.temporary" role="status" class="model-note">临时对话不保存到历史，刷新后不恢复，空闲 30 分钟自动清理。</p>
      <div v-if="error || runs.error" role="alert">
        {{ error || runs.error }}
        <button v-if="runs.error" aria-label="重新查询" @click="runs.restore()">重新查询</button>
      </div>
      <Transcript v-if="started" :turns="runs.turns" :can-retry="ready" @retry="send(true)" />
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
        <Composer ref="input" v-model="draft" :ready="ready && !!draft.trim()"
                  :running="runs.current?.status === 'running'" :can-stop="!!runs.current?.id"
                  :stopping="runs.stopping" @send="send()" @stop="runs.stop()">
          <ModelPicker @change="selectModel" />
        </Composer>
        <div class="model-note">
          <span id="draft-note">{{ preview ? 'Ctrl + Enter 发送' : selection ? '发送前请先确认调用说明' : '当前仅可编辑草稿，暂不发送消息' }}</span>
          <button type="button" aria-controls="model-notice" :aria-expanded="noticeOpen"
                  :disabled="checkingModel" @click="noticeOpen = !noticeOpen">调用说明</button>
          <span v-if="preview" role="status">
            回答：{{ preview.answer }}
            <template v-if="preview.alternate_router"> · 自动档工具决策：{{ preview.router }} 或 {{ preview.alternate_router }}</template>
            <template v-else-if="preview.router !== preview.answer"> · 工具决策：{{ preview.router }}</template>
          </span>
        </div>
        <div v-if="noticeOpen" id="model-notice">
          <strong>外部模型调用说明</strong>
          <p>实际发送消息时，后端会将问题和必要的对话上下文发给硅基流动，可能按模型和用量产生费用。请勿输入密码、密钥或其他敏感信息。</p>
          <p>普通对话可按需读取你主动保存的记忆，相关内容会随上下文发给模型。记忆索引在本机计算，临时对话不读写长期记忆。</p>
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
    <Memories v-if="memoriesOpen && session.user && !runs.temporary" :user-id="session.user.id" @close="memoriesOpen = false" />
    <TracePanel v-if="traceOpen" :turn="runs.current" />
  </div>
</template>

<style scoped lang="scss">
.bottom { width: min(736px, 88%); margin: 0 auto 20px; max-height: 64vh; overflow-y: auto; padding: 6px; }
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
