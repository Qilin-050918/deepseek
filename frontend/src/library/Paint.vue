<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, errorMessage } from '../api'
import type { Drawing } from '../runs/types'

interface Artwork { id: string; model: string; simulated: boolean; created_at: string }
interface Gallery { model: string | null; sizes: string[]; simulated: boolean; items: Artwork[] }
const props = defineProps<{ userId: string; prompt: string; temporary: boolean }>()
const emit = defineEmits<{ close: []; generate: [payload: Drawing] }>()
const text = ref(props.prompt)
const original = ref<string | null>(null)
const gallery = ref<Gallery>()
const size = ref('')
const error = ref('')
const submitted = ref(false)
const promptInput = ref<HTMLTextAreaElement>()

onMounted(async () => {
  promptInput.value?.focus()
  try {
    const { data } = await api.get<Gallery>('/images', {
      params: { temporary: props.temporary }, headers: { 'X-Workspace-User': props.userId },
    })
    gallery.value = data
    size.value = data.sizes[0] ?? ''
  } catch (cause) { error.value = errorMessage(cause) }
})
function optimize() {
  original.value = text.value
  text.value = `主体：${text.value.trim()}。突出视觉中心，画面层次清晰，光线自然，色彩协调。`
}
function restore() {
  if (original.value !== null) text.value = original.value
  original.value = null
}
function submit() {
  if (submitted.value || !gallery.value?.model || !text.value.trim() || text.value.length > 2000) return
  submitted.value = true
  emit('generate', { text: text.value.trim(), models: [gallery.value.model], output: 'image',
    image_confirmed: true, image_size: size.value || undefined })
}
</script>

<template>
  <div class="paint" role="dialog" aria-label="AI 绘画" aria-modal="true" @keydown.esc="emit('close')">
    <main>
      <header>
        <h1>AI 绘画</h1>
        <button aria-label="取消绘画" @click="emit('close')">返回聊天</button>
      </header>
      <div class="studio" :class="{ single: temporary }">
        <section>
          <h2>画面描述</h2>
          <textarea v-model="text" ref="promptInput" rows="7" maxlength="2000" aria-label="绘图提示词"
                    placeholder="想画什么？试着描述主体、环境、光线和风格。"></textarea>
          <div class="line">
            <button :disabled="!text.trim() || original !== null || text.length > 1940" aria-label="优化提示词" @click="optimize">本地优化提示词</button>
            <button v-if="original !== null" aria-label="还原原文" @click="restore">还原原文</button>
            <small>{{ text.length }} / 2000</small>
          </div>
          <p v-if="error" role="alert">{{ error }}</p>
          <p v-else-if="!gallery">正在读取模型能力…</p>
          <p v-else-if="!gallery.model">绘图服务尚未核验，暂不生成。仍可查看已有作品。</p>
          <template v-else>
            <div class="line"><strong>{{ gallery.model }}</strong>
              <select v-if="gallery.sizes.length" v-model="size" aria-label="图片尺寸">
                <option v-for="s in gallery.sizes" :key="s" :value="s">{{ s }}</option>
              </select>
            </div>
            <p v-if="gallery.simulated">模拟生成 · 固定测试图，不调用外部绘图服务。</p>
            <p v-else>只发送上述提示词和生成参数至硅基流动，可能产生费用。每次确认生成 1 张，超时不自动重试。</p>
            <p v-if="temporary">临时图片不会加入作品库，关闭临时对话前请自行下载。</p>
          </template>
          <button class="primary" aria-label="确认生成一张" :disabled="!gallery?.model || !text.trim() || text.length > 2000 || submitted"
                  @click="submit">确认生成 1 张</button>
        </section>
        <section v-if="!temporary">
          <h2>我的作品</h2>
          <p v-if="!gallery?.items.length">暂无作品。生成的图片将在这里显示。</p>
          <div v-else class="gallery">
            <figure v-for="item in gallery.items" :key="item.id">
              <a :href="`/api/images/${item.id}/preview`" target="_blank" rel="noopener">
                <img :src="`/api/images/${item.id}/preview`" alt="预览绘图作品" loading="lazy">
              </a>
              <figcaption>{{ item.simulated ? '模拟生成' : item.model }} · <a :href="`/api/images/${item.id}/download`">下载</a></figcaption>
            </figure>
          </div>
        </section>
      </div>
    </main>
  </div>
</template>

<style scoped>
.paint { position:fixed; inset:0; overflow:auto; background:#f6f8fd; color:#203152; z-index:110 }
.paint main { width:min(1180px,92vw); margin:36px auto; display:block }
header,.line { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap }
h1 { font-size:26px } h2 { font-size:18px; margin:0 0 20px }
.studio { display:grid; grid-template-columns:minmax(325px,2fr) 3fr; gap:22px; margin-top:18px }
.single { grid-template-columns:1fr; max-width:600px; margin-inline:auto }
section { padding:24px; background:white; border:1px solid #dce3ef; border-radius:18px }
textarea { width:100%; font:inherit; padding:14px; line-height:1.6; resize:vertical; border-radius:12px; border:1px solid #d0daee }
button, select { border:1px solid #cfdaec; background:white; color:#2949aa; padding:9px 14px; border-radius:10px }
.line { margin:12px 0 22px }
.primary { width:100%; padding:14px; background:#365fee; color:white }
button:disabled { opacity:.5; cursor:not-allowed }
p, small, figcaption { color:#516080; font-size:14px; line-height:1.65 }
.gallery { display:grid; grid-template-columns:repeat(auto-fill,minmax(160px,1fr)); gap:14px }
figure { margin:0; overflow-wrap:anywhere } img { width:100%; aspect-ratio:1; object-fit:contain; border-radius:12px; background:#f6f8fd }
</style>
