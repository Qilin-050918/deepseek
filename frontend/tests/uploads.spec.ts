import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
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

test('仅对当前选中的图片单独授权，移除后清除同意', async () => {
  const view = mount(Composer, { props: { userId: 'u', chatId: 'chat', modelValue: '比较', ready: true,
    running: false, canStop: false, stopping: false, visionModel: '离线视觉' } })
  view.vm.restore([{ id: 'a', name: 'a.png' }, { id: 'b', name: 'b.png' }])
  await flushPromises()
  const consent = view.get('input[type=checkbox]')
  expect((consent.element as HTMLInputElement).checked).toBe(false)
  await consent.setValue(true)
  await view.get('[aria-label="发送"]').trigger('click')
  expect(view.emitted('send')?.[0]).toEqual([['a','b'], true])
  await view.get('[aria-label="移除 a.png"]').trigger('click')
  expect((consent.element as HTMLInputElement).checked).toBe(false)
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

test('上传视频默认本地，只有确认才提交本次关键帧授权', async () => {
  const sent: unknown[] = []
  api.defaults.adapter = async config => {
    if (config.method === 'post') sent.push(config.params?.frame_model)
    return { config, data: { model: 'mock-vision', csrf_token: 'test', items: [] }, headers:{}, status:200, statusText:'' }
  }
  const view = mount(Composer, { props: { userId: 'u', chatId: 'chat', modelValue: '', ready: true,
    running: false, canStop: false, stopping: false } })
  const dialog = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  const picker = view.get('input[type=file]')
  Object.defineProperty(picker.element, 'files', { value: [new File(['x'], 'a.mp4')] })
  try {
    for (let i = 0; i < 2; i++) { await picker.trigger('change'); await flushPromises() }
    expect(sent).toEqual([undefined, 'mock-vision'])
  } finally { dialog.mockRestore() }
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
