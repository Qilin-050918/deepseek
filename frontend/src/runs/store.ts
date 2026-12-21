import { computed, onUnmounted, reactive, ref } from 'vue'
import { api, post, requestHeaders } from '../api'
import { appendDelta, readEvents } from './stream'
import type { RunInput, Snapshot, Turn } from './types'

interface Bookmark {
  chat: string
  ids: string[]
  pending?: string
}

function fromSnapshot(data: Snapshot): Turn {
  return {
    candidates: data.candidates, adopted_id:data.adopted_id,
    id: data.id, feedback: data.feedback, input: data.input, status: data.status, effort: data.effort,
    answers: data.candidates ? Object.fromEntries(data.candidates.map(c => [c.id,c.answer])) : { [data.candidate_id]: data.answer }, error: data.error ?? undefined,
    head_id: data.head_id, question_id: data.question_id, versions: data.versions,
    tokens: data.usage?.total_tokens, trace: data.trace ?? [],
  }
}

export function useRuns(userId: string) {
  const key = `active-run:${userId}`
  const chatId = ref('')
  const headId = ref<string | null>(null)
  const turns = ref<Turn[]>([])
  const current = computed(() => turns.value.at(-1))
  const stopping = ref(false)
  const restoring = ref(false)
  const error = ref('')
  const busy = computed(() => restoring.value || stopping.value || !!error.value || current.value?.status === 'running')
  let reader: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let generation = 0

  function reset(id = '') {
    generation++
    clearTimeout(timer)
    reader?.abort()
    reader = undefined
    chatId.value = id
    turns.value = []
    error.value = ''
    stopping.value = restoring.value = false
    headId.value = null
  }
  onUnmounted(() => reset())

  const temporary = ref(false)
  function selectChat(id: string, ephemeral = false) {
    reset(id)
    temporary.value = ephemeral
    sessionStorage.removeItem(key)
  }

  // 只存当前标签页的编号。首帧之前用请求编号，收到后替换成运行编号。
  function remember(pending?: string) {
    if (temporary.value) return
    const ids = turns.value.map(t => t.id).filter(Boolean)
    if (!pending && !ids.length) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify({ chat: chatId.value, ids, pending }))
  }

  function apply(data: Snapshot, target?: Turn) {
    if (!data.id || data.chat_id !== chatId.value || !data.input) throw new Error('运行记录无效')
    if (target) Object.assign(target, fromSnapshot(data))
    else turns.value.push(fromSnapshot(data))
    error.value = ''
    headId.value = data.head_id
    remember()
    if (data.status === 'running') {
      clearTimeout(timer)
      timer = setTimeout(() => restore(), 1000)
    }
  }

  async function restore(attempt = 0) {
    const active = current.value
    const saved = temporary.value && active ? JSON.stringify({ chat: chatId.value, ids: active.id ? [active.id] : [],
      pending: active.id ? undefined : active.input.request_id }) : sessionStorage.getItem(key)
    if (!saved || stopping.value || restoring.value) return
    const version = generation
    clearTimeout(timer)
    restoring.value = true
    try {
      const mark: Bookmark = JSON.parse(saved)
      const chat = encodeURIComponent(mark.chat)
      const ids = [...mark.ids]
      const latest = mark.pending ? null : ids.pop()
      const path = latest ? `/runs/${encodeURIComponent(latest)}`
        : `/conversations/${chat}/runs/by-request/${encodeURIComponent(mark.pending!)}`
      const headers = { 'X-Workspace-User': userId }
      // 只在重载时按原顺序恢复先前各轮；轮询期间仅查询最后一轮。
      const prior: Turn[] = []
      if (!turns.value.length) {
        for (const id of ids) {
          const { data } = await api.get<Snapshot>(`/runs/${encodeURIComponent(id)}`, { headers })
          if (generation !== version) return
          if (data.chat_id !== mark.chat || data.id !== id) throw new Error('会话记录不一致')
          prior.push(fromSnapshot(data))
        }
      }
      const { data } = await api.get<Snapshot>(path, { headers })
      if (generation !== version) return
      if (latest ? data.id !== latest : data.input.request_id !== mark.pending) throw new Error('请求不一致')
      const target = current.value
      chatId.value = mark.chat
      turns.value.push(...prior)
      apply(data, target)
    } catch (cause) {
      if (generation !== version) return
      if ((cause as { response?: { status?: number } }).response?.status === 404 &&
          !JSON.parse(saved).pending) {
        selectChat('')
        return
      }
      // 查询失败不等于生成已中断，不能把未知结果当成允许再次计费的失败。
      error.value = '暂时无法确认生成状态，请重新查询或新建对话'
      if (attempt < 3) timer = setTimeout(() => restore(attempt + 1), 1000 * 2 ** attempt)
    } finally {
      if (generation === version) restoring.value = false
    }
  }

  async function send(id: string, input: RunInput) {
    if (busy.value) return
    const version = ++generation
    clearTimeout(timer)
    chatId.value = id
    const turn = reactive<Turn>({ id: '', input, status: 'running', answers: {} })
    turns.value.push(turn)
    const controller = reader = new AbortController()
    let submitted = false
    try {
      const headers = await requestHeaders()
      if (version !== generation) return
      remember(input.request_id)
      submitted = true
      const response = await fetch(`/api/conversations/${encodeURIComponent(id)}/runs`, {
        method: 'POST', signal: controller.signal, credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-Workspace-User': userId, ...headers },
        body: JSON.stringify(input),
      })
      if (version !== generation) return
      const type = response.headers.get('content-type') ?? ''
      if (type.includes('application/json')) {
        const data = await response.json()
        if (version !== generation) return
        if (response.ok) apply(data, turn)
        else {
          turn.status = 'failed'
          turn.error = data.message || '发送失败，请重试'
          remember()
        }
        return
      }
      if (!response.ok || !type.includes('text/event-stream') || !response.body) throw new Error('没有收到事件流')
      let seq = 0
      for await (const event of readEvents(response.body)) {
        if (version !== generation || controller.signal.aborted) return
        if (event.seq !== ++seq || (turn.id && event.run_id !== turn.id)) throw new Error('事件序号不连续')
        if (!turn.id) {
          turn.id = event.run_id
          remember()
        }
        if (event.type === 'run.started') turn.effort = event.data.effort
        if (event.type === 'answer.delta') appendDelta(turn.answers, event)
        if (event.type === 'candidate.started' && event.candidate_id && event.data.alias) {
          turn.candidates ??= []
          turn.candidates.push({ id:event.candidate_id, alias:event.data.alias, status:'running', answer:'', effort:event.data.effort, trace:[] })
        }
        const side = turn.candidates?.find(c => c.id === event.candidate_id)
        if (side) {
          if (event.type === 'answer.delta') side.answer = turn.answers[side.id]
          if (event.type === 'usage') side.usage = event.data
          if (event.type === 'candidate.completed' || event.type === 'candidate.failed') {
            side.status = event.type === 'candidate.completed' ? 'completed' : 'failed'
            side.elapsed_ms = event.data.elapsed_ms
          }
          if (event.data.warning) side.trace?.push({...event,type:'context.warning',data:{message:event.data.warning}})
          if (event.type.startsWith('node.') || event.type.startsWith('tool.') || event.type === 'citation') side.trace?.push(event)
          continue
        }
        if (event.type === 'usage') turn.tokens = event.data.total_tokens
        if (['image','image.confirmation_needed','context.warning','citation'].includes(event.type) || event.type.startsWith('node.') || event.type.startsWith('tool.')) {
          turn.trace ??= []
          turn.trace.push(event)
        }
        if (event.type === 'run.completed') {
          headId.value = event.data.head_id ?? null
          turn.head_id = headId.value
          turn.question_id = event.data.question_id
          turn.status = 'completed'
        } else if (event.type === 'run.cancelled') turn.status = 'cancelled'
        else if (event.type === 'run.failed') {
          turn.status = event.data.status === 'interrupted' ? 'interrupted' : 'failed'
          turn.error = event.data.message || '生成失败，请重试'
        }
        if (turn.status !== 'running') {
          for (const side of turn.candidates ?? []) if (side.status === 'running') side.status = event.data.unfinished ?? turn.status
          return
        }
      }
      throw new Error('连接提前结束')
    } catch {
      if (controller.signal.aborted || version !== generation) return
      if (submitted) await restore()
      else {
        turn.status = 'failed'
        turn.error = '消息尚未发送，请检查连接后重试'
      }
    } finally {
      if (reader === controller) reader = undefined
    }
  }

  async function adopt(cid: string) {
    const turn = turns.value.find(t => !t.adopted_id && t.candidates?.some(side => side.id === cid))
    if (!turn || busy.value || turn.status !== 'completed') return
    const snapshot = await post<Snapshot>(`/runs/${turn.id}/adopt/${cid}`, undefined, userId)
    if (turns.value.includes(turn)) apply(snapshot, turn)
  }

  async function stop() {
    const turn = current.value
    if (!turn?.id || turn.status !== 'running' || stopping.value) return
    const version = ++generation
    stopping.value = true
    restoring.value = false
    clearTimeout(timer)
    // 独立请求不使用读取流的 AbortSignal。以服务端终态为准。
    const result = post<Snapshot>(`/runs/${encodeURIComponent(turn.id)}/cancel`, undefined, userId)
    reader?.abort()
    try {
      const snapshot = await result
      if (generation === version) apply(snapshot, turn)
    } catch {
      if (generation === version) {
        error.value = '停止结果尚未确认，请重新查询'
        timer = setTimeout(() => restore(), 500)
      }
    } finally {
      if (generation === version) stopping.value = false
    }
  }

  function loadHistory(id: string, rows: Snapshot[], head: string | null) {
    if (rows.some(row => row.chat_id !== id)) throw new Error('历史记录不一致')
    selectChat(id)
    turns.value = rows.map(fromSnapshot)
    headId.value = head
    // 已完成的历史可从所选版本链整体恢复，不保留可能过时的运行编号。
  }

  return reactive({ temporary, chatId, headId, turns, current, busy, stopping, error, send, stop, adopt, restore, selectChat, loadHistory })
}
