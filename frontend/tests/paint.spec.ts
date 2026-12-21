import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test } from 'vitest'
import Paint from '../src/library/Paint.vue'
import { api } from '../src/api'

enableAutoUnmount(afterEach)
async function open(temporary = false) {
  const calls: string[] = []
  api.defaults.adapter = async config => {
    calls.push(config.method + ' ' + config.url)
    return { config, data: { model: '测试绘图', sizes: ['512x512'], simulated: true, items: [] },
      status: 200, statusText: '', headers: {} }
  }
  const view = mount(Paint, { props: { userId: 'u', prompt: '海边灯塔', temporary } })
  await flushPromises()
  return { view, calls }
}

test.each([false, true])('t20_06 普通和临时均只允许确认生成一张，临时不显示作品库 %s', async temporary => {
  const { view } = await open(temporary)
  expect(view.text()).toContain('模拟生成')
  expect(view.text().includes('我的作品')).toBe(!temporary)
  expect(view.findAll('option').map(item => item.text())).toEqual(['512x512'])
  const button = view.get('[aria-label="确认生成一张"]')
  await button.trigger('click')
  await button.trigger('click')
  const calls = view.emitted('generate')!
  expect(calls).toHaveLength(1)
  expect(calls[0][0]).toMatchObject({ text:'海边灯塔', image_confirmed:true, image_size:'512x512', output:'image', models:['测试绘图'] })
})

test('t20_07 优化提示词可还原，取消没有生成请求', async () => {
  const { view, calls } = await open()
  await view.get('[aria-label="优化提示词"]').trigger('click')
  expect(view.get('textarea').element.value).not.toBe('海边灯塔')
  await view.get('[aria-label="还原原文"]').trigger('click')
  expect(view.get('textarea').element.value).toBe('海边灯塔')
  await view.get('[aria-label="取消绘画"]').trigger('click')
  expect(view.emitted('generate')).toBeUndefined()
  expect(calls).toEqual(['get /images'])
})
