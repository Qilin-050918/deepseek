<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Turn } from '../runs/types'

import Citations from '../runs/Citations.vue'

const props = defineProps<{ turns: Turn[]; canRetry: boolean }>()
const emit = defineEmits<{ retry: [] }>()
const log = ref<HTMLElement>()
const labels = { running: '正在生成…', completed: '', failed: '生成失败', cancelled: '已停止', interrupted: '生成中断' }
watch(() => props.turns.at(-1), () => {
  if (log.value) log.value.scrollTop = log.value.scrollHeight
}, { deep: true, flush: 'post', immediate: true })
</script>

<template>
  <section ref="log" aria-label="消息记录" role="log" class="transcript">
    <article v-for="(turn, i) in turns" :key="turn.input.request_id">
      <div class="question">{{ turn.input.text }}</div>
      <strong>知舟</strong>
      <div v-for="(text, id) in turn.answers" :key="id" class="answer">{{ text }}</div>
      <p v-for="event in turn.trace?.filter(e => e.type === 'context.warning')" :key="event.seq" class="status">{{ event.data.message }}</p>
      <Citations :events="turn.trace" />
      <div class="status" v-if="turn.status !== 'completed'">
        <span>{{ turn.error || labels[turn.status] }}</span>
        <button v-if="i === turns.length - 1 && turn.status !== 'running'" :disabled="!canRetry"
                aria-label="重试生成" @click="emit('retry')">重新生成</button>
      </div>
    </article>
  </section>
</template>

<style scoped lang="scss">
.transcript { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 0; }
article { margin: 0 auto 28px; width: min(736px, 88%); font-size: 16px; }
.question, .answer { white-space: pre-wrap; overflow-wrap: anywhere; }
.question { margin: 0 0 18px auto; width: fit-content; max-width: 85%; padding: 10px 16px; border-radius: 16px; background: #edf2ff; }
strong { color: #3154d2; font-size: 14px; }
.answer { margin-top: 6px; line-height: 1.8; }
.status { margin-top: 8px; color: #69758b; font-size: 13px; }
.status button { color: #365fee; }
.status button:disabled { color: #69758b; cursor: not-allowed; }
</style>
