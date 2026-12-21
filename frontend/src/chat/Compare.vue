<script setup lang="ts">
import { sideTurn, type Turn } from '../runs/types'
import RichMessage from './RichMessage.vue'
import MessageActions from './MessageActions.vue'
import Citations from '../runs/Citations.vue'
defineProps<{turn:Turn; busy:boolean; temporary?:boolean; chatId?:string; userId?:string}>()
const emit=defineEmits<{ adopt:[id:string]; details:[turn:Turn] }>()
const labels={running:'生成中',failed:'生成失败',completed:'已完成',interrupted:'已中断',cancelled:'已停止'}
</script>
<template>
  <div class="comparison">
    <section v-for="side in turn.candidates" :key="side.id" :class="{selected:turn.adopted_id===side.id}">
      <b>{{ side.alias }}</b> · {{ labels[side.status] }}
      <div class="metrics">Token：{{ side.usage?.total_tokens ?? '未提供' }} · {{ side.elapsed_ms == null ? '耗时未提供' : side.elapsed_ms+' ms' }}</div>
      <RichMessage class="answer" :text="side.answer" :complete="side.status==='completed'" />
      <template v-for="e in side.trace" :key="e.seq">
        <small v-if="e.type==='context.warning' || e.type==='tool.failed'">{{ e.data.message }}</small>
        <small v-if="e.type==='tool.completed'">已调用 {{ e.data.tool }} · {{ e.data.count }} 条</small>
      </template>
      <Citations :events="side.trace" />
      <MessageActions :turn="sideTurn(turn,side)" :text="side.answer" :user-id="userId" :chat-id="chatId" :busy="busy"
                      :temporary="!!temporary" @details="emit('details',$event)" />
      <b v-if="turn.adopted_id===side.id">已采用</b>
      <button v-else-if="!turn.adopted_id && turn.status==='completed' && side.status==='completed'" :disabled="busy"
              :aria-label="'采用 '+side.alias" @click="emit('adopt', side.id)">采用此回答</button>
    </section>
  </div>
  <p v-if="!turn.adopted_id && turn.status==='completed'">请先采用一个成功的回答，再继续提问。</p>
</template>
<style scoped>
.comparison { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin-top:8px }
section { border:1px solid var(--line,#dbe1ec); border-radius:14px; padding:14px; overflow-wrap:anywhere; min-width:0 }
.metrics,small { display:block; font-size:13px; opacity:.8; margin:4px 0 12px }
.selected { border-color:var(--accent,#365fee) }
button { background:var(--accent,#365fee); color:white; font-size:14px }
</style>
