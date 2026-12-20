import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, test, vi } from 'vitest'
import App from '../src/App.vue'
import { api } from '../src/api'
import { useSession } from '../src/auth/session'
import { createAppRouter } from '../src/router'

enableAutoUnmount(afterEach)
afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

const steps = [
  { type: 'node.started', data: { node: 'decide', model: 'router' } },
  { type: 'node.completed', data: { node: 'decide', elapsed_ms: 7 } },
  { type: 'node.started', data: { node: 'tool' } },
  { type: 'tool.started', data: { tool: 'search_public', summary: '北京 天气' } },
  { type: 'tool.completed', data: { tool: 'search_public', summary: '北京 天气', elapsed_ms: 29, count: 2 } },
  { type: 'node.completed', data: { node: 'tool', elapsed_ms: 30 } },
  { type: 'citation', data: { id: 1, title: '气象台', url: 'https://example.org/weather' } },
  { type: 'citation', data: { id: 2, title: '恶意链接', url: 'javascript:alert(1)' } },
].map((event, index) => ({ ...event, seq: index + 2, run_id: 'run', candidate_id: 'a' }))

async function open(restore = false) {
  const calls: string[] = []
  const pinia = createPinia()
  useSession(pinia).user = { id: 'u', username: '甲' }
  if (restore) sessionStorage.setItem('active-run:u', JSON.stringify({ chat: 'chat', ids: ['run'] }))
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    calls.push(path)
    const data = new Map<string, unknown>([
      ['/api/health', { status: 'ok' }], ['/api/auth/csrf', { csrf_token: 'csrf' }],
      ['/api/conversations', { id: 'chat' }],
      ['/api/models', { models: [{ alias: 'local', label: '离线', enabled: true, efforts: ['auto'] }] }],
      ['/api/models/resolve', { answer: 'local', router: 'router', effort: 'off' }],
      ['/api/runs/run', { id: 'run', chat_id: 'chat', candidate_id: 'a', status: 'completed',
        input: { models: ['local'], text: '北京天气', request_id: 'req' }, answer: '晴[网页 1]', trace: steps }],
    ]).get(path)
    if (!data) throw new Error(path)
    return { config, data, headers: {}, status: 200, statusText: 'OK' }
  }
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, calls }
}

test('t09_08 刷新后仍可查看真实工具摘要、耗时、来源，缺失用量不填零', async () => {
  const { wrapper } = await open(true)
  expect(wrapper.find('#trace').exists()).toBe(false)
  await wrapper.get('.trace-toggle').trigger('click')
  const panel = wrapper.get('#trace').text()
  for (const label of ['Tavily', '北京 天气', '2 条', '29 ms', '未提供', 'router']) expect(panel).toContain(label)
  expect(panel).not.toContain('已中断')
  const links = wrapper.findAll('.transcript a')
  expect(links).toHaveLength(1)
  expect(links[0].text()).toContain('气象台')
  expect(links[0].attributes('href')).toBe('https://example.org/weather')
  expect(links[0].attributes('rel')).toContain('noreferrer')
})

test('t09_09 生成时收起再展开可见已有节点，不触发停止或重复提交', async () => {
  const { wrapper, calls } = await open()
  const fetch = vi.fn((_url: string, init: RequestInit) => {
    const stream = new ReadableStream({ start(controller) {
      const frames = [{ type: 'run.started', run_id: 'run', seq: 1, data: {} }, ...steps]
      controller.enqueue(new TextEncoder().encode(frames.map(e => `data: ${JSON.stringify(e)}\n\n`).join('')))
      init.signal?.addEventListener('abort', () => controller.close())
    } })
    return Promise.resolve(new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } }))
  })
  vi.stubGlobal('fetch', fetch)
  await wrapper.get('textarea').setValue('北京天气')
  await wrapper.get('[aria-controls=model-notice]').trigger('click')
  await wrapper.get('[aria-label=确认并预检]').trigger('click')
  await flushPromises()
  await wrapper.get('[aria-label=发送]').trigger('click')
  await flushPromises()
  const toggle = wrapper.get('.trace-toggle')
  await toggle.trigger('click')
  await toggle.trigger('click')
  expect(wrapper.find('#trace').exists()).toBe(false)
  await toggle.trigger('click')
  expect(wrapper.get('#trace').text()).toContain('Tavily')
  expect(wrapper.get('.transcript a').text()).toContain('气象台')
  expect(calls.filter(p => p.endsWith('/cancel'))).toHaveLength(0)
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(fetch.mock.calls[0][1].signal?.aborted).toBe(false)
})
