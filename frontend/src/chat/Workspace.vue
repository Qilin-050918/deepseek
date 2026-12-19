<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { errorMessage, getHealth, type ModelSelection } from '../api'
import ModelPicker from './ModelPicker.vue'
import { useSession } from '../auth/session'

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
const draft = ref('')
const input = ref<HTMLTextAreaElement>()

async function newChat() {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try {
    await session.createChat()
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
        <strong>新对话</strong>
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
      <div v-if="error" role="alert">{{ error }}</div>
      <section class="welcome" aria-labelledby="greeting">
        <svg class="illustration" viewBox="0 0 200 84" aria-hidden="true">
          <path fill="#eef5ff" d="M31 66a70 56 0 0 1 138 0Z" />
          <circle fill="#ffd98e" cx="131" cy="28" r="10" />
          <path stroke="#abc9fb" fill="none" stroke-linecap="round" stroke-width="2" d="M10 65h46m-16 7h22m77-7h51m-55 7h31M48 24q5-1 8 4 2-5 8-5m-1-10q3-1 5 2 2-3 5-3" />
          <use href="#boat" x="61" y="4" width="78" height="78" />
        </svg>
        <h1 id="greeting">你好，我是<span>知舟</span></h1>
        <p>今天想聊点什么？</p>
        <div class="composer">
          <textarea ref="input" v-model="draft" rows="3" aria-label="输入消息" placeholder="在这里输入消息…"></textarea>
          <div class="tools">
            <ModelPicker @change="selection = $event" />
            <button disabled aria-label="发送" aria-describedby="draft-note">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-7 7 7-7 7 7" /></svg>
            </button>
          </div>
        </div>
        <small id="draft-note">{{ selection ? '已选择模型，' : '' }}当前仅可编辑草稿，暂不发送消息</small>
      </section>
    </main>
    <aside v-if="traceOpen" id="trace" aria-label="执行过程">
      <h2>执行过程</h2>
      <p class="empty">暂无执行记录</p>
    </aside>
  </div>
</template>
