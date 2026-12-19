import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, test } from 'vitest'
import App from '../src/App.vue'
import { api } from '../src/api'
import { useSession } from '../src/auth/session'
import { createAppRouter } from '../src/router'

enableAutoUnmount(afterEach)
const models = [
  { alias: 'budget', label: '分档模型', enabled: true, reason: null, tools: false, efforts: ['auto', 'off', 'low', 'medium', 'high'] },
  { alias: 'binary', label: '二态模型', enabled: true, reason: null, tools: true, efforts: ['auto', 'off', 'on'] },
  { alias: 'offline', label: '待核验模型', enabled: false, reason: '尚未核验模型能力与费用', tools: false, efforts: ['auto'] },
]

async function openChat(items = models) {
  const pinia = createPinia()
  useSession(pinia).user = { id: 'u1', username: '甲' }
  const calls: string[] = []
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    calls.push(path)
    const data = path === '/api/health' ? { status: 'ok' } : { models: items }
    return { data, config, status: 200, statusText: 'OK', headers: {} }
  }
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, calls }
}

test('t05_07 从高强度切到二态模型后不能沿用旧档位', async () => {
  const { wrapper, calls } = await openChat()
  expect(calls).toContain('/api/models')
  const model = wrapper.get('select[aria-label="选择模型"]')
  const effort = wrapper.get('select[aria-label="思考强度"]')
  expect(effort.findAll('option').map(o => o.text())).toEqual(['自动', '关闭', '低', '中', '高'])
  await effort.setValue('high')
  await model.setValue('binary')
  expect(effort.findAll('option').map(o => o.text())).toEqual(['自动', '关闭', '开启'])
  expect((effort.element as HTMLSelectElement).value).toBe('auto')
  expect(model.get('[value=offline]').attributes('disabled')).toBeDefined()
  expect(wrapper.getComponent({ name: 'ModelPicker' }).emitted('change')?.at(-1)).toEqual([
    { alias: 'binary', effort: 'auto' },
  ])
})

test('t05_07 无可用模型时说明原因，保留草稿且禁止发送', async () => {
  const { wrapper } = await openChat([models[2]])
  expect(wrapper.text()).toContain('尚未核验模型能力与费用')
  expect(wrapper.get('[aria-label="发送"]').attributes('disabled')).toBeDefined()
  expect(wrapper.get('textarea').attributes('disabled')).toBeUndefined()
})
