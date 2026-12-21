<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { post, errorMessage } from '../api'
import type { Turn, Feedback } from '../runs/types'
import { speakLocal, stopSpeech } from './speech'
const props = defineProps<{ turn: Turn; text: string; userId?: string; chatId?: string; temporary: boolean; busy: boolean }>()
const emit = defineEmits<{ details: [turn: Turn] }>()
const speaking = ref(false), saving = ref(false), notice = ref('')
const feedback = ref<Feedback>(props.turn.feedback ?? {reaction:null, favorite:false})
async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); notice.value = '已复制' }
  catch { notice.value = '请手动选择并复制' }
}
async function update(change: Partial<Feedback>) {
  if (saving.value || !props.userId || !props.chatId || !props.turn.head_id) return
  saving.value = true
  notice.value = ''
  try { feedback.value = await post<Feedback>(`/conversations/${props.chatId}/feedback/${props.turn.head_id}`, change, props.userId) }
  catch (error) { notice.value = errorMessage(error) }
  finally { saving.value = false }
}
function read() {
  if (speaking.value) { stopSpeech(); speaking.value = false; return }
  notice.value = ''
  speaking.value = speakLocal(props.text, failed => {
    speaking.value = false
    if (failed) notice.value = '本机朗读失败，未使用在线语音'
  })
  if (!speaking.value) notice.value = '没有可用的本地中文语音，未发送正文'
}
onBeforeUnmount(() => { if (speaking.value) stopSpeech() })
</script>
<template>
  <div class="message-actions">
    <button aria-label="复制问题" @click="copy(turn.input.text)">复制问题</button>
    <button v-if="text" aria-label="复制回答" @click="copy(text)">复制回答</button>
    <button v-if="text" :aria-label="speaking ? '停止朗读' : '朗读'" @click="read">{{ speaking ? '停止朗读' : '朗读' }}</button>
    <button aria-label="执行详情" @click="emit('details', turn)">执行详情</button>
    <template v-if="!temporary && turn.status === 'completed' && turn.head_id">
      <button v-for="vote in (['up','down'] as const)" :key="vote" :disabled="saving || busy" :aria-pressed="feedback.reaction === vote"
              @click="update({reaction:feedback.reaction === vote ? null : vote})">{{ vote === 'up' ? '赞' : '踩' }}</button>
      <button :disabled="saving || busy" :aria-pressed="feedback.favorite" @click="update({favorite:!feedback.favorite})">{{ feedback.favorite ? '取消收藏回答' : '收藏回答' }}</button>
    </template>
    <span role="status">{{ notice }}</span>
  </div>
</template>
<style scoped>
.message-actions { display:flex; align-items:center; flex-wrap:wrap; font-size:13px; color:#536584; margin-top:8px }
button[aria-pressed=true] { color:var(--accent,#365fee); font-weight:bold }
</style>
