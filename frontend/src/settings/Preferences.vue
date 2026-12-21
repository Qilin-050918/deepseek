<script setup lang="ts">
import {computed, ref} from 'vue'
import type { Options } from './store'
import {errorMessage, type ModelInfo} from '../api'
const props=defineProps<{current:Options; models:ModelInfo[]; save:(next:Options)=>Promise<void>}>()
const emit=defineEmits<{close:[]; saved:[]}>()
const data=ref({...props.current})
const saving=ref(false), error=ref('')
const levels=computed(()=>props.models.find(m=>m.alias===data.value.default_model)?.efforts ?? ['auto'] as const)
const labels={auto:'自动',off:'关闭',on:'开启',low:'低',medium:'中',high:'高'}
async function submit(){
  if(saving.value) return
  saving.value=true
  try{await props.save(data.value); emit('saved')}
  catch(cause){error.value=errorMessage(cause)}
  finally{saving.value=false}
}
</script>
<template>
  <div class="overlay" @keydown.esc="!saving && emit('close')">
    <form role="dialog" aria-modal="true" aria-label="个人设置" @submit.prevent="submit">
      <h2>个人设置</h2>
      <p>设置保存到当前账号。已绑定的会话优先使用自己的模型和思考强度。</p>
      <fieldset :disabled="saving">
        <label>外观<select v-model="data.theme"><option value="system">跟随系统</option><option value="light">浅色</option><option value="dark">深色</option></select></label>
        <label>主题色<select v-model="data.accent"><option value="blue">海蓝</option><option value="teal">青绿</option><option value="purple">紫罗兰</option></select></label>
        <label>字号<select v-model="data.font_size"><option v-for="n in [14,16,18,20]" :key="n" :value="n">{{ n }} px</option></select></label>
        <label>聊天宽度<select v-model="data.width"><option v-for="n in [640,736,920,1120]" :key="n" :value="n">{{ n }} px</option></select></label>
        <label>布局<select v-model="data.layout"><option value="bubble">气泡</option><option value="document">文档</option></select></label>
        <label>代码主题<select v-model="data.code_theme"><option value="light">浅色</option><option value="dark">深色</option></select></label>
        <label>发送键<select v-model="data.shortcut"><option value="ctrl-enter">Ctrl + Enter</option><option value="enter">Enter</option></select></label>
        <label>默认模型<select v-model="data.default_model" @change="data.effort='auto'"><option value="">首个可用模型</option><option v-for="m in models" :key="m.alias" :value="m.alias" :disabled="!m.enabled">{{m.label}}</option></select></label>
        <label>默认思考强度<select v-model="data.effort"><option v-for="level in levels" :key="level" :value="level">{{labels[level]}}</option></select></label>
        <label><input v-model="data.auto_scroll" type="checkbox">自动跟随回答</label>
        <label><input v-model="data.trace_open" type="checkbox">默认展开执行面板</label>
      </fieldset>
      <p v-if="error" role="alert">{{error}}</p>
      <footer><button type="button" :disabled="saving" @click="emit('close')">取消</button><button :disabled="saving">保存设置</button></footer>
    </form>
  </div>
</template>
<style scoped>
.overlay {position:fixed;inset:0;z-index:30;background:#0e1a3655;display:grid;place-items:center}
form {background:var(--surface);border-radius:20px;padding:24px;width:590px;max-height:90vh;overflow:auto}
h2 {margin:0;font-size:21px;color:inherit}
p {font-size:13px;color:var(--muted)}
fieldset {margin:20px 0;border:none;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:15px 28px}
label {display:flex;align-items:center;gap:6px;font-size:14px}
select {margin-left:auto;width:136px;padding:7px;border:1px solid var(--line);border-radius:8px;font:inherit}
footer {text-align:right}
footer button:last-child {background:var(--accent);color:white;padding:8px 18px}
</style>
