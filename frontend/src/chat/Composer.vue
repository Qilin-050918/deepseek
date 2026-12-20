<script setup lang="ts">
import { ref } from 'vue'

const draft = defineModel<string>({ required: true })
defineProps<{ ready: boolean; running: boolean; canStop: boolean; stopping: boolean }>()
const emit = defineEmits<{ send: []; stop: [] }>()
const input = ref<HTMLTextAreaElement>()
defineExpose({ focus: () => input.value?.focus() })
</script>

<template>
  <div class="composer">
    <textarea ref="input" v-model="draft" rows="3" maxlength="32000" aria-label="输入消息"
              placeholder="在这里输入消息…" @keydown.ctrl.enter.prevent="ready && emit('send')"></textarea>
    <div class="tools">
      <slot />
      <button v-if="running" class="stop" aria-label="停止生成" :disabled="!canStop || stopping" @click="emit('stop')">
        {{ stopping ? '停止中…' : canStop ? '停止生成' : '连接中…' }}
      </button>
      <button v-else class="send" :disabled="!ready" aria-label="发送" aria-describedby="draft-note" @click="emit('send')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-7 7 7-7 7 7" /></svg>
      </button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.send:enabled { background: #365fee; color: white; border-radius: 50%; }
.stop, .tools .stop:disabled { background: #edf2ff; color: #2445b5; border-radius: 16px; white-space: nowrap; }
</style>
