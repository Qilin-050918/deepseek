<script setup lang="ts">
import { computed } from 'vue'
import Citations from './Citations.vue'
import type { RunEvent, Turn } from './types'

const props = defineProps<{ turn?: Turn }>()
const labels: Record<string, string> = { decide: '模型决策', answer: '生成回答', tool: '执行工具', search_public: 'Tavily 搜索', recall_memory: '检索长期记忆', search_knowledge: '检索知识库' }

// 每次循环独立显示；同一次调用开始和结束合成一张卡，保留开始事件中的模型。
const steps = computed(() => {
  const rows: { seq: number; name: string; status: string; data: RunEvent['data'] }[] = []
  const pending = new Map<string, number>()
  for (const { seq, type, data, candidate_id: candidateKey } of props.turn?.trace ?? []) {
    const [kind, phase] = type.split('.')
    if (kind !== 'node' && kind !== 'tool') continue
    const name = data.tool ?? data.node ?? 'tool'
    const key = `${candidateKey}:${kind}:${name}`
    const status = phase === 'failed' ? '失败' : phase === 'completed' ? '完成'
      : props.turn?.status === 'running' ? '进行中' : '已中断'
    const index = pending.get(key)
    if (phase !== 'started' && index !== undefined) {
      rows[index].status = status
      Object.assign(rows[index].data, data)
      pending.delete(key)
    } else {
      if (phase === 'started') pending.set(key, rows.length)
      rows.push({ seq, name, status, data: { ...data } })
    }
  }
  return rows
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
      </div>
      <ol>
        <li v-for="step in steps" :key="step.seq">
          <strong>{{ labels[step.name] ?? step.name }}</strong>
          <span :class="{ failed: step.status === '失败' }">{{ step.status }}</span>
          <p v-if="step.data.model">{{ step.data.model }}</p>
          <p v-if="step.data.summary">{{ step.data.summary }}</p>
          <p v-if="step.data.message" class="failed">{{ step.data.message }}</p>
          <small v-if="step.data.count != null">{{ step.data.count }} 条 · </small>
          <small>{{ step.data.elapsed_ms != null ? `${step.data.elapsed_ms} ms` : '耗时未提供' }}</small>
        </li>
      </ol>
      <Citations :events="turn.trace" />
    </template>
  </aside>
</template>

<style scoped>
#trace { overflow-y: auto; padding-bottom: 24px; overflow-wrap: anywhere; }
p { margin: 4px 0; }
ol { padding: 0; list-style: none; font-size: 13px; }
li { margin: 8px 0; padding: 10px 12px; border: 1px solid #e3e9f4; border-radius: 10px; background: white; }
span { float: right; color: #3154d2; }
small { color: #55637b; }
.failed { color: #ad2735; }
</style>
