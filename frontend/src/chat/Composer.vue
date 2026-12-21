<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Uploads from '../library/Uploads.vue'

const draft = defineModel<string>({ required: true })
const props = defineProps<{ shortcut?: 'enter'|'ctrl-enter'; userId: string; chatId: string; visionModel?: string; ready: boolean; running: boolean; canStop: boolean; stopping: boolean }>()
const emit = defineEmits<{ send: [ids: string[], vision?: boolean]; stop: [] }>()
const input = ref<HTMLTextAreaElement>()
const uploads = ref<InstanceType<typeof Uploads>>()
const enabled = computed(() => props.ready && !props.running && !uploads.value?.blocked)
const vision = ref(false)
watch(() => [props.visionModel, uploads.value?.pictures.join(',')], () => { vision.value = false })
const composing = ref(false)
function keydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.isComposing || composing.value || event.keyCode === 229 || event.repeat ||
      event.metaKey || event.shiftKey || event.altKey) return
  if (event.ctrlKey !== (props.shortcut !== 'enter')) return
  event.preventDefault()
  send()
}
function send() {
  if (!enabled.value) return
  const ids = uploads.value?.ids ?? []
  if (vision.value && props.visionModel && uploads.value?.pictures.length) emit('send', ids, true)
  else emit('send', ids)
  vision.value = false
}
defineExpose({ focus: () => input.value?.focus(), clear: () => uploads.value?.clear(),
  restore: (files: { id: string; name: string }[]) => uploads.value?.restore(files) })
</script>

<template>
  <div class="composer">
    <Uploads :key="chatId" ref="uploads" :user-id="userId" :chat-id="chatId" :disabled="running" />
    <div v-if="uploads?.pictures.length" class="consent">
      <label v-if="visionModel"><input type="checkbox" v-model="vision">允许本轮将 {{ uploads.pictures.length }} 张图片发送到 {{ visionModel }}，可能计费</label>
      <span v-else>当前只使用本地 OCR 与图片信息，预检后可查看视觉模型能力。</span>
    </div>
    <textarea ref="input" v-model="draft" rows="3" maxlength="32000" aria-label="输入消息"
              placeholder="在这里输入消息…" @paste="uploads?.paste($event)" @compositionstart="composing=true" @compositionend="composing=false" @keydown="keydown"></textarea>
    <div class="tools">
      <slot />
      <button v-if="running" class="stop" aria-label="停止生成" :disabled="!canStop || stopping" @click="emit('stop')">
        {{ stopping ? '停止中…' : canStop ? '停止生成' : '连接中…' }}
      </button>
      <button v-else class="send" :disabled="!enabled" aria-label="发送" aria-describedby="draft-note" @click="send">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-7 7 7-7 7 7" /></svg>
      </button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.consent { font-size: 13px; color: #405377; margin: 8px 0; }
.send:enabled { background: #365fee; color: white; border-radius: 50%; }
.stop, .tools .stop:disabled { background: #edf2ff; color: #2445b5; border-radius: 16px; white-space: nowrap; }
</style>
