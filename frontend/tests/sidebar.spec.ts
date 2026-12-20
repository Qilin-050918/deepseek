import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { useSession } from '../src/auth/session'
import { createAppRouter } from '../src/router'
import App from '../src/App.vue'
import Sidebar from '../src/chat/Sidebar.vue'
import { api } from '../src/api'
import { groups, restoreLast } from '../src/chat/catalog'

enableAutoUnmount(afterEach)
afterEach(() => vi.restoreAllMocks())
const now = new Date(2026, 11, 20, 0, 3)
const rows = [0, 1, 5].map((days, index) => ({ id: String(index), title: `课题${index}`,
  created_at: new Date(2026, 11, 20 - days, 0, 1).toISOString(), pinned: false, favorite: false, archived: false, folder: '' }))

test('t13_04 跨零点按本地日期分组，记录不重复', () => {
  const lists = groups(rows, now)
  expect(lists.map(g => g.label)).toEqual(['今天', '昨天', '最近 7 天'])
  expect(lists.flatMap(g => g.items.map(item => item.id))).toEqual(['0', '1', '2'])
})

test('t13_05 置顶与取消置顶保留原日期顺序', () => {
  const chats = structuredClone(rows)
  chats[2].pinned = true
  expect(groups(chats, now)[0].items[0].id).toBe('2')
  chats[2].pinned = false
  expect(groups(chats, now)[0].items[0].id).toBe('0')
})

async function open() {
  const changes: string[] = []
  api.defaults.adapter = async config => {
    const url = new URL(api.getUri(config), 'http://localhost')
    const view = url.searchParams.get('view')
    const folder = url.searchParams.get('folder')
    const items = view === 'favorites' ? [rows[1]] : view === 'archive' ? [rows[2]] : folder ? [rows[0]] : rows
    if (config.method === 'post') changes.push(url.pathname + ':' + config.data)
    return { config, data: { csrf_token: 'token', items, next_cursor: null }, status: 200, headers: {}, statusText: '' }
  }
  const wrapper = mount(Sidebar, { props: { userId: 'u', active: '', disabled: false, models: [] } })
  await flushPromises()
  return { wrapper, changes }
}

test('t13_06 收藏、归档和文件夹仅切换列表', async () => {
  const { wrapper, changes } = await open()
  const ids = () => wrapper.findAll('[data-chat]').map(row => row.attributes('data-chat'))
  const filter = wrapper.get('[aria-label=会话分类]')
  await filter.setValue('favorites'); await flushPromises()
  expect(ids()).toEqual(['1'])
  await filter.setValue('archive'); await flushPromises()
  expect(ids()).toEqual(['2'])
  await filter.setValue('normal'); await wrapper.get('[aria-label=筛选文件夹]').setValue('学习'); await flushPromises()
  expect(ids()).toEqual(['0'])
  expect(changes).toHaveLength(0)
})

test('t13_07 只批量移除所选会话，取消清空不发送删除', async () => {
  const { wrapper, changes } = await open()
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
  await wrapper.get('[data-chat="1"] input[type=checkbox]').setValue(true)
  await wrapper.get('[aria-label=批量移入回收站]').trigger('click'); await flushPromises()
  expect(changes).toEqual(['/api/conversations/batch-trash:{"ids":["1"]}'])
  await wrapper.get('[aria-label=会话分类]').setValue('trash'); await flushPromises()
  confirm.mockReturnValue(false)
  await wrapper.get('[aria-label=清空回收站]').trigger('click'); await flushPromises()
  expect(changes).toHaveLength(1)
})

test('t13_08 恢复本人最后会话，无访问权回到新会话', async () => {
  const load = vi.fn().mockResolvedValueOnce({ id: 'a' }).mockRejectedValueOnce({ response: { status: 404 } })
  expect(await restoreLast('a', load)).toEqual({ id: 'a' })
  expect(await restoreLast('b', load)).toBeNull()
  expect(await restoreLast(null, load)).toBeNull()
  expect(load).toHaveBeenCalledTimes(2)
})

test('工作区从上次会话加载版本、编辑问题创建独立草稿分支', async () => {
  const pinia = createPinia()
  useSession(pinia).user = { id: 'reader', username: '甲' }
  localStorage.setItem('last-chat:reader', 'original')
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const calls: string[] = []
  api.defaults.adapter = async config => {
    const path = config.url!
    calls.push(path)
    const data = path === '/conversations/original/history' ? { id: 'original', head_id: 'v1', turns: [{
      id: 'r', chat_id: 'original', input: { text: '原问题', models: ['m'], request_id: 'x' }, status: 'completed',
      candidate_id: 'a', answer: '旧回答', head_id: 'v1', question_id: 'q', versions: ['v1', 'v2'],
    }] } : path === '/conversations/original/fork' ? { id: 'branch' }
      : path === '/conversations/branch/history' ? { id: 'branch', head_id: null, turns: [] }
        : { status: 'ok', models: [], items: [], csrf_token: 'token' }
    return { config, data, status: 200, statusText: 'OK', headers: {} }
  }
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  expect(wrapper.text()).toContain('旧回答')
  expect(wrapper.findAll('[aria-label=回答版本] option')).toHaveLength(2)
  await wrapper.get('[aria-label=编辑问题]').trigger('click'); await flushPromises()
  expect(wrapper.get('textarea').element.value).toBe('原问题')
  expect(wrapper.text()).not.toContain('旧回答')
  expect(calls).toContain('/conversations/original/fork')
  expect(localStorage.getItem('last-chat:reader')).toBe('branch')
  localStorage.clear()
  sessionStorage.clear()
})
