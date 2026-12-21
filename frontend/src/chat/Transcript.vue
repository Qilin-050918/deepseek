<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import type { Mode } from './catalog'
import type { Turn } from '../runs/types'
import Citations from '../runs/Citations.vue'
import MessageActions from './MessageActions.vue'
import Compare from './Compare.vue'
import RichMessage from './RichMessage.vue'

const props = withDefaults(defineProps<{ mode?: Mode; autoScroll?: boolean; userId?: string; chatId?: string; turns: Turn[]; canRetry: boolean; temporary: boolean; busy: boolean }>(), {autoScroll:true})
const emit = defineEmits<{
  paint: [prompt: string]
  details: [turn: Turn]
  adopt: [id: string]
  resume: []
  retry: []
  regenerate: []
  fork: [turn: Turn, edit: boolean, mode: Mode]
  remove: [id: string]
  select: [id: string]
}>()
const branchModes = ref<Record<string, Mode>>({})
const log = ref<HTMLElement>()
function fork(turn: Turn, edit: boolean) {
  emit('fork', turn, edit, branchModes.value[turn.id] ?? props.mode ?? 'single')
}
const labels = { running: '正在生成…', completed: '', failed: '生成失败', cancelled: '已停止', interrupted: '生成中断' }
let following = true
let observer: ResizeObserver | undefined
const content = ref<HTMLElement>()
function track() {
  const el = log.value
  if (el) following = el.scrollHeight - el.scrollTop - el.clientHeight <= 16
}
function follow() {
  if (log.value && following && props.autoScroll !== false) log.value.scrollTop = log.value.scrollHeight
}
watch(() => props.turns.at(-1), follow, { deep:true, flush:'post' })
onMounted(() => {
  // Chrome 首次查询可能只触发异步加载。这里只取语音列表，不传正文。
  window.speechSynthesis?.getVoices()
  follow()
  if (window.ResizeObserver && content.value) {
    observer = new ResizeObserver(follow)
    observer.observe(content.value)
  }
})
onUnmounted(() => observer?.disconnect())
</script>

<template>
  <section ref="log" aria-label="消息记录" role="log" class="transcript" @scroll="track">
    <div ref="content">
    <article v-for="(turn, i) in turns" :key="turn.input.request_id">
      <div class="question">{{ turn.input.text }}
        <div v-for="(file, n) in turn.input.attachment_ids" :key="file">
          <a :href="`/api/files/${file}/preview`" target="_blank" rel="noopener">预览附件 {{ n + 1 }}</a> ·
          <a :href="`/api/files/${file}/download`">下载</a>
        </div>
      </div>
      <strong>知舟</strong>
      <Compare v-if="turn.candidates" :turn="turn" :busy="busy" :chat-id="chatId" :user-id="userId" :temporary="temporary"
               @adopt="emit('adopt',$event)" @details="emit('details',$event)" />
      <template v-else>
      <RichMessage v-for="(text, id) in turn.answers" :key="id" class="answer" :text="text" :complete="turn.status === 'completed'" />
      <p v-for="event in turn.trace?.filter(e => e.type === 'context.warning')" :key="event.seq" class="status">{{ event.data.message }}</p>
      <template v-for="event in turn.trace" :key="event.seq">
        <button v-if="event.type === 'image.confirmation_needed'" :disabled="busy" @click="emit('paint', turn.input.text)">检查提示词并绘图</button>
        <figure v-if="event.type === 'image' && event.data.image_id">
          <a :href="`/api/images/${event.data.image_id}/preview`" target="_blank" rel="noopener">
            <img :src="`/api/images/${event.data.image_id}/preview`" alt="预览生成图片">
          </a>
          <figcaption>{{ event.data.simulated ? '模拟生成 · ' : '' }}<a :href="`/api/images/${event.data.image_id}/download`">下载图片</a></figcaption>
        </figure>
      </template>
      <Citations :events="turn.trace" />
      <MessageActions :turn="turn" :text="Object.values(turn.answers).join('')" :chat-id="chatId" :user-id="userId"
                      :temporary="temporary" :busy="busy" @details="emit('details', $event)" />
      </template>
      <fieldset v-if="(!turn.candidates || turn.adopted_id) && !temporary && turn.status === 'completed' && turn.head_id" :disabled="busy" class="actions">
        <select aria-label="分支模式" :value="branchModes[turn.id] ?? mode ?? 'single'"
                @change="branchModes[turn.id] = ($event.target as HTMLSelectElement).value as Mode">
          <option value="single">单智能体分支</option><option value="multi">多智能体分支</option>
        </select>
        <button v-if="turn.question_id" aria-label="编辑问题" @click="fork(turn, true)">编辑并分支</button>
        <button aria-label="从此处分支" @click="fork(turn, false)">从此处分支</button>
        <button v-if="i === turns.length - 1 && turn.input.output !== 'image'" :disabled="!canRetry" @click="emit('regenerate')">重新回答</button>
        <select v-if="turn.versions && turn.versions.length > 1" aria-label="回答版本" :value="turn.head_id"
                @change="emit('select', ($event.target as HTMLSelectElement).value)">
          <option v-for="(v, index) in turn.versions" :key="v" :value="v">版本 {{ index + 1 }}</option>
        </select>
        <button aria-label="删除路径" @click="emit('remove', turn.head_id)">删除</button>
      </fieldset>
      <div class="status" v-if="turn.status !== 'completed'">
        <button v-if="!turn.candidates && turn.input.output !== 'image' && turn.id && i === turns.length - 1 && turn.status !== 'running' && Object.values(turn.answers).join('').trim()"
                :disabled="!canRetry" @click="emit('resume')">从中断处续写</button>
        <span>{{ turn.error || labels[turn.status] }}</span>
        <button v-if="!turn.candidates && turn.input.output !== 'image' && i === turns.length - 1 && turn.status !== 'running'" :disabled="!canRetry"
                aria-label="重试生成" @click="emit('retry')">重新生成</button>
      </div>
    </article>
    </div>
  </section>
</template>

<style scoped lang="scss">
figure { margin: 12px 0; font-size: 14px; color: #536584; }
figure img { max-width: min(100%, 420px); max-height: 45vh; border-radius: 12px; }
.transcript { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 0; }
article { margin: 0 auto 28px; width: min(var(--width,736px), 92%); font-size: var(--font-size,16px); }
.question { white-space: pre-wrap; overflow-wrap: anywhere; }
.question { margin: 0 0 18px auto; width: fit-content; max-width: 85%; padding: 10px 16px; border-radius: 16px; background: #edf2ff; }
strong { color: #3154d2; font-size: 14px; }
.answer { margin-top: 6px; line-height: 1.8; }
.actions { border: 0; padding: 0; display: flex; flex-wrap: wrap; margin: 8px 0; color: #536584; font-size: 13px; }
.actions button:disabled { opacity: .5; }
.actions select { border: 0; color: inherit; }
.status { margin-top: 8px; color: #69758b; font-size: 13px; }
.status button { color: #365fee; }
.status button:disabled { color: #69758b; cursor: not-allowed; }
</style>
