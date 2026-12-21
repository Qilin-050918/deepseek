import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, test } from 'vitest'
import App from '../src/App.vue'
import { api } from '../src/api'
import { useSession } from '../src/auth/session'
import { createAppRouter } from '../src/router'

enableAutoUnmount(afterEach)
test('t11_09 临时对话提示刷新不恢复，不显示收藏且不写入历史', async () => {
  const pinia = createPinia()
  const session = useSession(pinia)
  session.user = { id: 'temp', username: '甲' }
  const requests: string[] = []
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    const data = path === '/api/auth/csrf' ? { csrf_token: 'fake' } : path === '/api/conversations'
      ? { id: 'tmp', temporary: true } : { models: [], items: [] }
    if (config.method === 'post') requests.push(path + ':' + config.data)
    return { config, data, status: 200, statusText: 'OK', headers: {} }
  }
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  await wrapper.get('[aria-label=临时对话]').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('不恢复')
  expect(wrapper.find('[aria-label=收藏会话]').exists()).toBe(false)
  expect(requests[0]).toContain('"temporary":true')
  expect(session.chats).toEqual([])
  expect(sessionStorage.getItem('active-run:temp')).toBeNull()
  await wrapper.get('.composer textarea').setValue('临时绘图草稿')
  await wrapper.get('[aria-label=生图]').trigger('click')
  await flushPromises()
  expect(wrapper.get('.paint textarea').element).toHaveProperty('value', '临时绘图草稿')
  expect(wrapper.get('.workspace > main').attributes('inert')).toBeDefined()
  await wrapper.get('[aria-label=关闭临时对话]').trigger('click')
  await flushPromises()
  expect(wrapper.find('.paint').exists()).toBe(false)
  expect(requests[1]).toContain('/tmp/close')
})
