<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, errorMessage, post } from '../api'

const props = defineProps<{ userId: string }>()
defineEmits<{ close: [] }>()
const items = ref<{ id: string; text: string }[]>([])
const draft = ref('')
const pending = ref(false)
const busy = ref(false)
const error = ref('')

async function refresh(path?: string, text?: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (path) {
      await post(path, { text: text?.trim(), confirmed: true }, props.userId)
      if (path === '/memories') draft.value = ''
    }
    const { data } = await api.get('/memories', { headers: { 'X-Workspace-User': props.userId } })
    items.value = data.items
    pending.value = data.pending > 0
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
function remove(id: string) {
  if (window.confirm('确认删除这条长期记忆？原聊天记录不受影响。')) refresh(`/memories/${id}/delete`)
}
onMounted(() => refresh())
</script>

<template>
  <div class="veil" @click.self="$emit('close')">
    <section role="dialog" aria-label="长期记忆管理" aria-modal="true">
      <button class="close" aria-label="关闭记忆管理" @click="$emit('close')">关闭</button>
      <h3>长期记忆</h3>
      <p>这里只保存你主动添加的偏好。普通对话可按需读取，临时对话不可用。请勿填写敏感信息。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="pending" @click="refresh('/memories/sync')">有索引待同步，点击重试</button>
      <fieldset :disabled="busy">
        <textarea v-model="draft" maxlength="1000" aria-label="新增记忆" placeholder="例如：讲解时请先给出 Python 示例" />
        <button class="primary" :disabled="!draft.trim()" @click="refresh('/memories', draft)">保存为长期记忆</button>
        <div v-for="item in items" :key="item.id" class="entry">
          <textarea v-model="item.text" maxlength="1000" aria-label="编辑记忆" />
          <button aria-label="保存修改" :disabled="!item.text.trim()" @click="refresh(`/memories/${item.id}`, item.text)">保存修改</button>
          <button class="danger" aria-label="删除记忆" @click="remove(item.id)">删除</button>
        </div>
      </fieldset>
    </section>
  </div>
</template>

<style scoped>
.veil { position: fixed; inset: 0; z-index: 10; display: grid; place-items: center; background: #17254344; }
section { width: min(540px, 85vw); max-height: 80vh; overflow: auto; background: white; padding: 24px; border-radius: 20px; }
h3 { margin: 2px 0 10px; }
p { font-size: 14px; color: #53647a; }
fieldset { border: none; padding: 0; margin: 0; }
textarea { display: block; width: 100%; padding: 10px; border: 1px solid #d6dfee; border-radius: 8px; resize: vertical; }
button { margin-top: 6px; color: #3154d2; }
.primary { background: #365fee; color: white; padding: 6px 12px; }
.primary:hover:not(:disabled) { background: #2748c0; }
button:disabled { opacity: .5; }
.close { float: right; margin: 0; }
.danger { color: #ad2735; }
.entry { margin-top: 16px; }
</style>
