import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import Citations from '../src/runs/Citations.vue'

test('音轨及画面引用使用时间片段而不是页码', () => {
  const file_id = '2e13351b-454a-47d8-914d-91bf61926fbc'
  const events = ['音轨 02:35.250–03:12.000', '画面 01:02.000'].map((locator, i) => ({
    run_id: 'r', seq: i + 1, candidate_id: 'c', type: 'citation',
    data: { id: i + 1, file_id, title: 'a.mp4', locator },
  }))
  const view = mount(Citations, { props: { events } })
  expect(view.findAll('a').map(link => link.attributes('href'))).toEqual([
    `/api/files/${file_id}/preview#t=155.25`, `/api/files/${file_id}/preview#t=62`,
  ])
})

test('可信文件引用指向同源受控预览，页码来自解析结果', () => {
  const key = '2e13351b-454a-47d8-914d-91bf61926fbc'
  const events = [key, '../bad'].map((file_id, i) => ({ run_id: 'r', seq: i + 1, type: 'citation', candidate_id: 'c',
    data: { id: i + 1, title: '讲义.pdf', file_id, locator: '第 2 页' } }))
  const view = mount(Citations, { props: { events } })
  expect(view.findAll('a')).toHaveLength(1)
  expect(view.get('a').text()).toContain('第 2 页')
  expect(view.get('a').attributes('href')).toBe(`/api/files/${key}/preview#page=2`)
})
