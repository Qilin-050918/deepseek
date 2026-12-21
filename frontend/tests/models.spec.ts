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

test('t05_08 查看说明或取消不会发送草稿，也不会触发预检或模型请求', async () => {
  const { wrapper, calls } = await openChat()
  await wrapper.get('textarea').setValue('仅保留在本地的草稿')
  expect(wrapper.text()).toContain('调用说明')
  await wrapper.get('[aria-controls="model-notice"]').trigger('click')
  const notice = wrapper.get('#model-notice')
  expect(notice.text()).toContain('硅基流动')
  expect(notice.text()).toContain('费用')
  expect(notice.text()).toContain('上下文')
  await notice.get('[aria-label="暂不使用"]').trigger('click')
  await flushPromises()
  expect(wrapper.find('#model-notice').exists()).toBe(false)
  expect(calls.sort()).toEqual(['/api/conversations?view=normal&q=&folder=&cursor=', '/api/health', '/api/models', '/api/preferences'])
  expect(wrapper.get('textarea').element.value).toBe('仅保留在本地的草稿')
})

test('自动档在发送前说明可能启用的备用决策模型', async () => {
  const { wrapper } = await openChat()
  api.defaults.adapter = async config => ({
    config, headers: {}, status: 200, statusText: 'OK',
    data: api.getUri(config) === '/api/auth/csrf' ? { csrf_token: 'csrf' }
      : { answer: 'binary', router: 'binary', alternate_router: '备用路由', effort: 'off' },
  })
  await wrapper.get('[aria-label="选择模型"]').setValue('binary')
  await wrapper.get('[aria-controls="model-notice"]').trigger('click')
  await wrapper.get('[aria-label="确认并预检"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('.model-note').text()).toContain('备用路由')
})

test('t05_08 确认后只给本地接口发送选项，展示分工，换模型后重新确认', async () => {
  const { wrapper } = await openChat()
  const requests: { path: string; body?: string }[] = []
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    requests.push({ path, body: config.data })
    const data = path === '/api/auth/csrf'
      ? { csrf_token: 'test-token' }
      : { answer: 'budget', router: 'binary', effort: 'medium' }
    return { config, data, headers: {}, status: 200, statusText: 'OK' }
  }
  await wrapper.get('textarea').setValue('私有草稿')
  await wrapper.get('[aria-label="思考强度"]').setValue('medium')
  await wrapper.get('[aria-controls="model-notice"]').trigger('click')
  await wrapper.get('[aria-label="确认并预检"]').trigger('click')
  await flushPromises()
  expect(requests.map(r => r.path)).toEqual(['/api/auth/csrf', '/api/models/resolve'])
  expect(JSON.parse(requests[1].body!)).toEqual({ alias: 'budget', effort: 'medium' })
  expect(wrapper.text()).toContain('回答：budget')
  expect(wrapper.text()).toContain('工具决策：binary')
  await wrapper.get('[aria-label="选择模型"]').setValue('binary')
  expect(wrapper.text()).not.toContain('回答：budget')
  expect(wrapper.text()).toContain('调用说明')
  expect(requests).toHaveLength(2)
})
