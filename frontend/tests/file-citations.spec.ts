import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import Citations from '../src/runs/Citations.vue'

test('可信文件引用指向同源受控预览，页码来自解析结果', () => {
  const key = '2e13351b-454a-47d8-914d-91bf61926fbc'
  const events = [key, '../bad'].map((file_id, i) => ({ run_id: 'r', seq: i + 1, type: 'citation', candidate_id: 'c',
    data: { id: i + 1, title: '讲义.pdf', file_id, locator: '第 2 页' } }))
  const view = mount(Citations, { props: { events } })
  expect(view.findAll('a')).toHaveLength(1)
  expect(view.get('a').text()).toContain('第 2 页')
  expect(view.get('a').attributes('href')).toBe(`/api/files/${key}/preview#page=2`)
})
