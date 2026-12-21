<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { getModels, type Effort, type ModelInfo, type ModelSelection } from '../api'

const props = defineProps<{ bound?: string; boundEffort?: Effort; defaultModel?: string; defaultEffort?: Effort; resetKey?: number }>()
const emit = defineEmits<{ change: [value: ModelSelection | null]; loaded: [models: ModelInfo[]] }>()
const labels: Record<Effort, string> = {
  auto: '自动', off: '关闭', on: '开启', low: '低', medium: '中', high: '高',
}
const models = ref<ModelInfo[]>([])
const loading = ref(false)
const failed = ref(false)
const alias = ref('')
const effort = ref<Effort>('auto')
const selected = computed(() => models.value.find(model => model.alias === alias.value && model.enabled))

function publish() {
  const model = selected.value
  emit('change', model && model.efforts.includes(effort.value)
    ? { alias: model.alias, effort: effort.value } : null)
}

function switchModel() {
  effort.value = 'auto'
  publish()
}

function restore() {
  const preferred = props.bound || props.defaultModel
  const model = models.value.find(m => m.enabled && m.alias === preferred) ??
    (props.bound ? undefined : models.value.find(m => m.enabled))
  alias.value = model?.alias ?? ''
  const level = props.bound ? props.boundEffort : props.defaultEffort
  effort.value = level && preferred === alias.value && model?.efforts.includes(level) ? level : 'auto'
  publish()
}
watch(() => [props.bound, props.boundEffort, props.defaultModel, props.defaultEffort, props.resetKey], restore)

async function load() {
  loading.value = true
  failed.value = false
  try {
    models.value = await getModels()
    emit('loaded', models.value)
  } catch {
    failed.value = true
    models.value = []
    alias.value = ''
  } finally {
    loading.value = false
    restore()
  }
}
onMounted(load)
</script>

<template>
  <div class="model-picker">
    <select v-model="alias" aria-label="选择模型" :disabled="!models.length" @change="switchModel">
      <option v-if="!selected" disabled value="">{{ loading ? '加载模型…' : '暂无可用模型' }}</option>
      <option v-for="model in models" :key="model.alias" :value="model.alias" :disabled="!model.enabled">
        {{ model.label }}{{ model.reason ? ` · ${model.reason}` : '' }}
      </option>
    </select>
    <label v-if="selected && selected.efforts.length > 1">
      思考
      <select v-model="effort" aria-label="思考强度" @change="publish">
        <option v-for="level in selected.efforts" :key="level" :value="level">{{ labels[level] }}</option>
      </select>
    </label>
    <template v-if="failed">
      <span>模型列表加载失败</span>
      <button type="button" aria-label="重新加载模型" @click="load">重新加载</button>
    </template>
    <span v-else-if="!selected && !loading">{{ models[0]?.reason || '暂未配置模型' }}</span>
  </div>
</template>

<style scoped lang="scss">
.model-picker {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
  text-align: left;
  select, label {
    max-width: 100%;
    padding: 6px 10px;
    border-radius: 10px;
    background: #f3f6ff;
    color: #31476f;
    border: 1px solid #dfe6f7;
    font: inherit;
  }
  select { cursor: pointer; max-width: 182px; }
  select:focus-visible { outline: 2px solid #365fee; }
  label select { padding: 0; border: none; color: #365fee; }
  button { padding: 4px; color: #365fee; }
}
</style>
