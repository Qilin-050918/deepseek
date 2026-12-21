import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test } from 'vitest'
import { api } from '../src/api'
import Knowledge from '../src/library/Knowledge.vue'

enableAutoUnmount(afterEach)
test('批量入库部分失败时重试跳过已成功文件', async () => {
  const sent: string[] = []
  const items = [{ id: 'k', name: '课本', ready: false, documents: [] }]
  api.defaults.adapter = async config => {
    if (config.url === '/knowledge-bases/k/documents') {
      sent.push(JSON.parse(config.data).file_id)
      if (sent.length === 2) throw new Error('模拟配额不足')
    }
    const files = ['a','b'].map(id => ({ id, name: `${id}.txt`, status: 'ready' }))
    return { config, data: { csrf_token: 'test', items: config.url === '/files' ? files : items, quota: 10, used: 5 },
      status: 200, headers: {}, statusText: '' }
  }
  const view = mount(Knowledge, { props: { userId: 'u', chatId: 'c', modelValue: '', temporary: false } })
  await view.get('[aria-label="管理知识库"]').trigger('click')
  await flushPromises()
  const picker = document.querySelector<HTMLInputElement>('.knowledge input[type=file]')!
  Object.defineProperty(picker, 'files', { value: [new File(['a'],'a.txt'),new File(['b'],'b.txt')] })
  picker.dispatchEvent(new Event('change'))
  await flushPromises()
  for (let n=0; n<2; n++) {
    Array.from(document.querySelectorAll<HTMLButtonElement>('.knowledge button')).find(btn => btn.textContent === '确认入库')!.click()
    await flushPromises()
  }
  expect(sent).toEqual(['a','b','b'])
})

test('t16_08 刷新恢复已就绪的库；失败文档不可选，可单独重试', async () => {
  const items = [{ id: 'ready', name: '课程', ready: true, documents: [] },
    { id: 'bad', name: '练习', ready: false, documents: [{ id: 'd', name: 'a.txt', status: 'failed', version: 0 }] }]
  const requests: string[] = []
  let selected = ''
  api.defaults.adapter = async config => {
    if (config.method === 'post') {
      requests.push(config.url!)
      if (config.url!.endsWith('/knowledge')) selected = JSON.parse(config.data).kb_id
    }
    return { config, data: { csrf_token: 'test', items, quota: 1000000000, used: 50 }, status: 200, headers: {}, statusText: '' }
  }
  const open = async () => {
    const wrapper = mount(Knowledge, { props: { userId: 'u', chatId: 'c', modelValue: selected, temporary: false } })
    await flushPromises()
    return wrapper
  }
  const first = await open()
  expect(first.find('select').exists()).toBe(false)
  await first.get('[aria-label="加载知识库"]').trigger('click')
  await flushPromises()
  await first.get('[aria-label="选择知识库"]').setValue('ready')
  await flushPromises()
  expect(requests).toEqual(['/conversations/c/knowledge'])
  first.unmount()
  const saved = selected
  selected = ''
  const next = await open()
  await next.setProps({ modelValue: saved })
  await flushPromises()
  expect((next.get('select').element as HTMLSelectElement).value).toBe('ready')
  expect(next.find('select[aria-label="选择知识库"] option[value="bad"]').exists()).toBe(false)
  await next.get('[aria-label="管理知识库"]').trigger('click')
  const retry = document.querySelector<HTMLButtonElement>('[role="dialog"] [aria-label="重试 a.txt"]')
  expect(retry).not.toBeNull()
  retry!.click()
  await flushPromises()
  expect(requests.at(-1)).toBe('/knowledge-bases/bad/documents/d/retry')
})
