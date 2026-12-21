<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Citations from './Citations.vue'
import type { RunEvent, Turn } from './types'

const props = defineProps<{ turn?: Turn }>()
const labels: Record<string, string> = {
  decide:'模型决策', answer:'生成回答', tool:'执行工具', search_public:'Tavily 搜索',
  recall_memory:'检索长期记忆', search_knowledge:'检索知识库', plan:'主管 · 任务规划',
  dispatch:'主管 · 任务调度', summary:'主管 · 汇总', direct:'主管 · 直接回答',
  chat:'问答写作', search:'网页搜索', rag:'知识库查证', image:'绘图', code:'代码分析', document:'资料分析',
}
interface Step {
  seq: number; name: string; status: string; data: RunEvent['data']
  children: Step[]; citations: RunEvent[]
}
const folded = ref(new Set<number>())
watch(() => [props.turn?.id, props.turn?.input.models[0]].join(':'), () => folded.value.clear())
function toggle(seq: number) {
  if (folded.value.has(seq)) folded.value.delete(seq)
  else folded.value.add(seq)
}
const trace = computed(() => {
  let budget: RunEvent['data'] | undefined
  const rows: Step[] = []
  const citations: RunEvent[] = []
  const pending = new Map<string, Step>()
  const tasks = new Map<string, Step>()
  for (const event of props.turn?.trace ?? []) {
    const { seq, type, data, candidate_id } = event
    if (data.generations_used != null) budget = data
    const [kind, phase] = type.split('.')
    const group = `${candidate_id}:${data.task_id ?? ''}`
    const parent = tasks.get(group)
    if (type === 'citation') {
      (parent?.citations ?? citations).push(event)
      continue
    }
    if (kind !== 'node' && kind !== 'tool') continue
    const name = data.tool ?? data.role ?? data.node ?? 'tool'
    const key = `${group}:${kind}:${name}`
    const status = data.skipped ? '已跳过' : phase === 'failed' ? '失败' : phase === 'completed' ? '完成'
      : props.turn?.status === 'running' ? '进行中' : '已中断'
    const existing = pending.get(key)
    if (phase !== 'started' && existing) {
      existing.status = status
      Object.assign(existing.data, data)
      pending.delete(key)
    } else {
      const step: Step = {seq, name, status, data:{...data}, children:[], citations:[]}
      if (phase === 'started') pending.set(key, step)
      if (data.node === 'specialist') tasks.set(group, step)
      if (parent && kind === 'tool') parent.children.push(step)
      else rows.push(step)
    }
  }
  return { rows, citations, budget }
})
</script>

<template>
  <aside id="trace" aria-label="执行过程">
    <h2>执行过程</h2>
    <p v-if="!turn" class="empty">暂无执行记录</p>
    <template v-else>
      <div class="empty">
        <p>回答模型：{{ turn.input.models[0] }}</p>
        <p>实际思考档位：{{ turn.effort ?? '未提供' }}</p>
        <p>总用量：{{ turn.tokens ?? '未提供' }}</p>
        <template v-if="trace.budget">
          <p>工具调用：{{ trace.budget.tools_used }} / 6</p>
          <p>模型调用：{{ trace.budget.generations_used }} / 12</p>
        </template>
      </div>
      <ol>
        <li v-for="step in trace.rows" :key="step.seq" :data-task="step.data.task_id">
          <div class="heading">
            <button v-if="step.data.task_id" :aria-expanded="!folded.has(step.seq)" @click="toggle(step.seq)">
              {{ folded.has(step.seq) ? '▸' : '▾' }} {{ labels[step.name] ?? step.name }}
            </button>
            <strong v-else>{{ labels[step.name] ?? step.name }}</strong>
            <span :class="{ failed: step.status === '失败' }">{{ step.status }}</span>
          </div>
          <template v-if="!folded.has(step.seq)">
            <small v-if="step.data.task_id">任务 {{ step.data.task_id }}</small>
            <p v-if="step.data.depends_on?.length">依赖：{{ step.data.depends_on.join('、') }}</p>
            <p v-if="step.data.model">{{ step.data.model }}</p>
            <p v-if="step.data.summary">{{ step.data.summary }}</p>
            <p v-if="step.data.message" class="failed">{{ step.data.message }}</p>
            <small v-if="step.data.count != null">{{ step.data.count }} 条 · </small>
            <small>{{ step.data.elapsed_ms != null ? `${step.data.elapsed_ms} ms` : '耗时未提供' }}</small>
            <small v-if="step.data.total_tokens != null || (step.data.model && trace.budget)"> · {{ step.data.total_tokens ?? '未提供' }} Token</small>
            <div v-for="child in step.children" :key="child.seq" class="child">
              {{ labels[child.name] ?? child.name }} · {{ child.status }}
              <p v-if="child.data.summary">{{ child.data.summary }}</p>
              <small v-if="child.data.count != null">{{ child.data.count }} 条 · </small>
              <small>{{ child.data.elapsed_ms == null ? '耗时未提供' : `${child.data.elapsed_ms} ms` }}</small>
            </div>
            <Citations :events="step.citations" />
          </template>
        </li>
      </ol>
      <Citations :events="trace.citations" />
    </template>
  </aside>
</template>

<style scoped>
#trace { overflow-y: auto; padding-bottom: 24px; overflow-wrap: anywhere; }
p { margin: 4px 0; }
ol { padding: 0; list-style: none; font-size: 13px; }
li { margin: 8px 0; padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background:var(--surface); }
.heading { display:flex; justify-content:space-between; align-items:center; gap:4px }
.heading button { padding:2px 0; font-weight:600 }
.heading span { color:var(--accent); white-space:nowrap }
.child { border-left:2px solid var(--line); padding-left:8px; margin-top:8px; }
small { color:var(--muted); font-size:12px }
.failed, .heading .failed { color:#c74352 }
</style>
