import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, expect, test } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import { AxiosError } from 'axios'
import App from '../src/App.vue'
import { api } from '../src/api'
import { createAppRouter } from '../src/router'

enableAutoUnmount(afterEach)
const user = { id: 'user-a', username: '测试用户' }
let loggedIn: boolean
let calls: string[]

beforeEach(() => {
  loggedIn = false
  calls = []
  localStorage.clear()
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    calls.push(path)
    const result = (data: unknown, status = 200) => ({ config, data, status, headers: {}, statusText: '' })
    if (path === '/api/auth/csrf') return result({ csrf_token: 'test-csrf' })
    if (config.method === 'post') expect(config.headers.get('X-CSRF-Token')).toBe('test-csrf')
    if (path === '/api/auth/register') return result(user, 201)
    if (path === '/api/auth/login') {
      expect(JSON.parse(config.data)).toEqual({ username: user.username, password: 'test-only-password' })
      loggedIn = true
    }
    if (path === '/api/auth/me' || path === '/api/auth/login') {
      if (loggedIn) return result(user)
      throw new AxiosError('请登录', '401', config, undefined, result({}, 401))
    }
    if (path === '/api/auth/logout') {
      loggedIn = false
      return result(null, 204)
    }
    if (path === '/api/conversations' && loggedIn) return result({ id: 'chat-1', mode: 'single' }, 201)
    if (path === '/api/conversations' && !loggedIn) {
      throw new AxiosError('请登录', '401', config, undefined, result({}, 401))
    }
    if (path === '/api/models') return result({ models: [] })
    if (path === '/api/health') return result({ status: 'ok' })
    throw new Error('未预期的请求：' + path)
  }
})

async function openPage(path = '/') {
  const pinia = createPinia()
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push(path)
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { router, wrapper, pinia }
}

test('t04_01 未登录不展示私有页面，跳转登录页', async () => {
  const { router, wrapper } = await openPage()
  expect(router.currentRoute.value.path).toBe('/login')
  expect(wrapper.find('textarea').exists()).toBe(false)
  expect(wrapper.find('input[type=password]').exists()).toBe(true)
})

test('t04_02 两次密码不匹配不提交，修正后注册并回到登录表单', async () => {
  const { wrapper } = await openPage('/login')
  expect(wrapper.text()).toContain('注册')
  await wrapper.get('button[type=button]').trigger('click')
  await wrapper.get('[name=username]').setValue(user.username)
  await wrapper.get('[name=password]').setValue('test-only-password')
  await wrapper.get('[name=confirm]').setValue('different')
  await wrapper.get('form').trigger('submit')
  expect(wrapper.text()).toContain('两次密码不一致')
  expect(calls).not.toContain('/api/auth/register')
  await wrapper.get('[name=confirm]').setValue('test-only-password')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.text()).toContain('注册成功')
  expect(calls.filter(path => path === '/api/auth/register')).toHaveLength(1)
  expect(wrapper.find('[name=confirm]').exists()).toBe(false)
})

test('t04_03 登录后刷新由后端恢复用户，无本地存储凭据', async () => {
  const { wrapper, router } = await openPage('/login')
  await wrapper.get('[name=username]').setValue(user.username)
  await wrapper.get('[name=password]').setValue('test-only-password')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(router.currentRoute.value.path).toBe('/')
  wrapper.unmount()
  const refreshed = await openPage()
  expect(refreshed.router.currentRoute.value.path).toBe('/')
  expect(refreshed.pinia.state.value.session.user).toEqual(user)
  expect(calls).toContain('/api/auth/me')
  expect(localStorage.length).toBe(0)
})

test('t04_06 新建私有会话后退出，清除当前用户、列表和草稿，后退不能恢复', async () => {
  loggedIn = true
  const { wrapper, router, pinia } = await openPage()
  await wrapper.get('[aria-label="新建对话"]').trigger('click')
  await flushPromises()
  expect(calls).toContain('/api/conversations')
  expect(pinia.state.value.session.chats[0].id).toBe('chat-1')
  await wrapper.get('textarea').setValue('私有内容')
  await wrapper.get('[aria-label="退出登录"]').trigger('click')
  await flushPromises()
  expect(calls).toContain('/api/auth/logout')
  expect(pinia.state.value.session.user).toBeNull()
  expect(pinia.state.value.session.chats).toEqual([])
  expect(router.currentRoute.value.path).toBe('/login')
  await router.push('/')
  expect(router.currentRoute.value.path).toBe('/login')
  expect(wrapper.find('textarea').exists()).toBe(false)
})

test('t04_06 登录过期时不继续显示私有页面', async () => {
  loggedIn = true
  const { wrapper, router, pinia } = await openPage()
  loggedIn = false
  await wrapper.get('[aria-label="新建对话"]').trigger('click')
  await flushPromises()
  expect(pinia.state.value.session.user).toBeNull()
  expect(router.currentRoute.value.path).toBe('/login')
})
