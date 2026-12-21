import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test } from 'vitest'
import { api } from '../src/api'
import Composer from '../src/chat/Composer.vue'

enableAutoUnmount(afterEach)
async function open(fail = false) {
  const requests: string[] = []
  api.defaults.adapter = async config => {
    let data: unknown = { csrf_token: 'test' }
    if (config.method === 'post') {
      requests.push(config.url!)
      data = config.url!.endsWith('retry') ? { id: 'b', name: 'b.txt', status: 'ready' } : {
        items: (config.data as FormData).getAll('files').map(file => {
          const name = (file as File).name
          return { id: name[0], name, status: fail && name === 'b.txt' ? 'failed' : 'ready', error: '内容损坏' }
        }),
      }
    }
    return { config, data, status: 200, headers: {}, statusText: '' }
  }
  const wrapper = mount(Composer, { props: { userId: 'u', chatId: 'chat', modelValue: '问', ready: true,
    running: false, canStop: false, stopping: false } })
  const picker = wrapper.get('input[type=file]')
  Object.defineProperty(picker.element, 'files', { value: [new File(['a'], 'a.txt'), new File(['b'], 'b.txt')] })
  await picker.trigger('change')
  await flushPromises()
  return { wrapper, requests }
}

test('t14_12 多选和粘贴后只发送保留的附件', async () => {
  const { wrapper } = await open()
  await wrapper.get('textarea').trigger('paste', { clipboardData: { files: [new File(['c'], 'c.txt')] } })
  await flushPromises()
  await wrapper.get('[aria-label="移除 b.txt"]').trigger('click')
  await wrapper.get('[aria-label="发送"]').trigger('click')
  expect(wrapper.emitted('send')?.[0]).toEqual([['a', 'c']])
})

test('编辑分支回填可移除的草稿附件', async () => {
  const view = mount(Composer, { props: { userId: 'u', chatId: 'branch', modelValue: '新问题', ready: true,
    running: false, canStop: false, stopping: false } })
  view.vm.restore([{ id: 'a', name: 'a.txt' }, { id: 'b', name: 'b.txt' }])
  await flushPromises()
  await view.get('[aria-label="移除 a.txt"]').trigger('click')
  await view.get('[aria-label="发送"]').trigger('click')
  expect(view.emitted('send')?.[0]).toEqual([['b']])
})

test('t14_13 只重试失败文件', async () => {
  const { wrapper, requests } = await open(true)
  expect(wrapper.text()).toContain('内容损坏')
  expect(wrapper.get('[aria-label="发送"]').attributes('disabled')).toBeDefined()
  await wrapper.get('[aria-label="重试 b.txt"]').trigger('click')
  await flushPromises()
  expect(requests.filter(path => path.endsWith('retry'))).toEqual(['/files/b/retry'])
  expect(wrapper.text()).not.toContain('内容损坏')
})
