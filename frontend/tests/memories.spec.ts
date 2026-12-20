import { flushPromises, mount } from '@vue/test-utils'
import { expect, test, vi } from 'vitest'
import { api } from '../src/api'
import Memories from '../src/library/Memories.vue'

test('t12_08 明确保存后可编辑、重载、删除本人记忆', async () => {
  let items = [{ id: 'm1', text: '旧偏好' }]
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    if (path === '/api/memories/m1') {
      const body = JSON.parse(config.data)
      expect(body.confirmed).toBe(true)
      items[0].text = body.text
    }
    if (path === '/api/memories/m1/delete') items = []
    return { config, data: { csrf_token: 'csrf', items: structuredClone(items) }, status: 200, headers: {}, statusText: '' }
  }
  const open = () => mount(Memories, { props: { userId: 'u' } })
  const first = open()
  await flushPromises()
  await first.get('[aria-label=编辑记忆]').setValue('用中文举例')
  await first.get('[aria-label=保存修改]').trigger('click')
  await flushPromises()
  first.unmount()
  const second = open()
  await flushPromises()
  expect((second.get('[aria-label=编辑记忆]').element as HTMLTextAreaElement).value).toBe('用中文举例')
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
  await second.get('[aria-label=删除记忆]').trigger('click')
  await flushPromises()
  expect(second.find('[aria-label=编辑记忆]').exists()).toBe(false)
  confirm.mockRestore()
  second.unmount()
})
