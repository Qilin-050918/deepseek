import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { AxiosAdapter } from 'axios'
import { api } from '../src/api'
import { createPinia } from 'pinia'
import { useSession } from '../src/auth/session'
import { createMemoryHistory } from 'vue-router'
import App from '../src/App.vue'
import { createAppRouter } from '../src/router'

enableAutoUnmount(afterEach)

// 仅替换网络传输层，让路径拼接、响应解析和页面更新都走真实代码。
const respondOk: AxiosAdapter = async config => ({
  config, data: { status: 'ok' }, status: 200, statusText: 'OK', headers: {},
})
const request = vi.fn<AxiosAdapter>()
beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  request.mockReset().mockImplementation(respondOk)
  api.defaults.adapter = async config => {
    const ok = { config, status: 200, statusText: 'OK', headers: {} }
    if (config.url === '/preferences') return { ...ok, data:{} }
    if (config.url === '/models') return { ...ok, data: { models: [] } }
    if (config.url === '/conversations' && config.method === 'get') return { ...ok, data: { items: [] } }
    return request(config)
  }
})

test('t02_02 健康接口返回 ok 时显示服务已连接', async () => {
  const wrapper = await openHome()
  expect(wrapper.text()).toContain('服务已连接')
  expect(request).toHaveBeenCalledTimes(1)
  const [config] = request.mock.calls[0]
  expect(config.method).toBe('get')
  expect(api.getUri(config)).toBe('/api/health')
})

async function openHome() {
  const pinia = createPinia()
  useSession(pinia).user = { id: 'user-a', username: '甲' }
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

test('t02_01 首页展示欢迎区和输入框，新建对话清空当前草稿', async () => {
  const wrapper = await openHome()
  expect(wrapper.text()).toContain('新建对话')
  expect(wrapper.get('h1').isVisible()).toBe(true)
  const input = wrapper.get('textarea')
  expect(input.isVisible()).toBe(true)
  await input.setValue('一段草稿')
  request.mockImplementation(async config => {
    const response = await respondOk(config)
    if (api.getUri(config) === '/api/auth/csrf') return { ...response, data: { csrf_token: 'test-csrf' } }
    if (api.getUri(config) === '/api/conversations') return { ...response, status: 201, data: { id: 'new-chat' } }
    return response
  })
  await wrapper.get('[aria-label="新建对话"]').trigger('click')
  await flushPromises()
  expect(input.element.value).toBe('')
})

test.each(['网络中断', '返回异常内容'])('t02_03 %s 时提示无法连接并保留页面', async reason => {
  if (reason === '网络中断') request.mockRejectedValueOnce(new Error('offline'))
  else request.mockImplementationOnce(async config => ({ ...await respondOk(config), data: '<html>' }))
  const wrapper = await openHome()
  expect(wrapper.text()).toContain('无法连接后端')
  expect(wrapper.text()).not.toContain('服务已连接')
  expect(wrapper.get('textarea').isVisible()).toBe(true)
})

test('t02_04 失败后点击重试，无需刷新即可恢复，草稿仍在', async () => {
  request.mockRejectedValueOnce(new Error('offline'))
  const wrapper = await openHome()
  await wrapper.get('textarea').setValue('保留我')
  expect(wrapper.text()).toContain('重试')
  await wrapper.get('[aria-label="重试"]').trigger('click')
  await flushPromises()
  expect(request).toHaveBeenCalledTimes(2)
  expect(wrapper.text()).toContain('服务已连接')
  expect(wrapper.text()).not.toContain('无法连接后端')
  expect(wrapper.get('textarea').element.value).toBe('保留我')
})

test('t02_04 已连接后可以主动检查是否断线', async () => {
  const wrapper = await openHome()
  request.mockRejectedValueOnce(new Error('offline'))
  await wrapper.get('[aria-label="检查连接"]').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('无法连接后端')
  expect(wrapper.text()).toContain('重试')
})

test('t02_05 历史栏与执行面板分别开关，彼此不影响', async () => {
  const wrapper = await openHome()
  const history = () => wrapper.find('#history').exists()
  const trace = () => wrapper.find('#trace').exists()
  expect(history()).toBe(true)
  expect(trace()).toBe(false)
  const toggleHistory = wrapper.get('[aria-controls="history"]')
  const toggleTrace = wrapper.get('[aria-controls="trace"]')
  await toggleHistory.trigger('click')
  expect(history()).toBe(false)
  expect(trace()).toBe(false)
  await toggleTrace.trigger('click')
  expect(trace()).toBe(true)
  expect(history()).toBe(false)
  await toggleHistory.trigger('click')
  expect(history()).toBe(true)
  expect(trace()).toBe(true)
  await toggleTrace.trigger('click')
  expect(trace()).toBe(false)
  expect(history()).toBe(true)
})

test('t02_05 窄电脑窗口默认收起辅助栏，仍可打开', async () => {
  vi.stubGlobal('innerWidth', 900)
  try {
    const wrapper = await openHome()
    expect(wrapper.find('#history').exists()).toBe(false)
    await wrapper.get('[aria-controls="history"]').trigger('click')
    expect(wrapper.find('#history').exists()).toBe(true)
  } finally {
    vi.unstubAllGlobals()
  }
})

test('t02_06 输入区没有手动搜索档位，未接入模型时禁止发送', async () => {
  const wrapper = await openHome()
  expect(wrapper.find('[data-test="search-mode"]').exists()).toBe(false)
  const composer = wrapper.get('.composer')
  for (const control of composer.findAll('select, [role="combobox"]')) {
    expect(['选择模型', '思考强度']).toContain(control.attributes('aria-label'))
  }
  expect(composer.text()).not.toContain('搜索')
  await composer.get('textarea').setValue('草稿')
  expect(composer.get('button[aria-label="发送"]').attributes('disabled')).toBeDefined()
})
