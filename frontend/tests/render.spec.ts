import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
import RichMessage from '../src/chat/RichMessage.vue'
import { fileName, renderMessage } from '../src/chat/render'

vi.mock('mermaid', () => ({ default: { initialize() {}, render: async () => ({ svg: '<svg><text>开始</text><script>bad</script></svg>' }) } }))
afterEach(() => vi.restoreAllMocks())
const code = 'const x = 1\n  // 保持缩进\n'
const snippet = '```js\n' + code + '```'
async function render(text: string, complete = true) {
  const view = mount(RichMessage, { props: { text, complete } })
  await flushPromises()
  return view
}

test('t21_01 标题、列表和表格', async () => {
  const view = await render('## 标题\n\n- 内容\n\n|甲|乙|\n|---|---|\n|1|2|')
  expect(view.findAll('h2,ul,table')).toHaveLength(3)
})
test('t21_02 流式未闭合代码先保留原文，完成后只高亮一次', async () => {
  const view = await render(snippet.slice(0,-3),false)
  expect(view.text()).toContain('const')
  expect(view.find('.hljs').exists()).toBe(false)
  await view.setProps({ text: snippet, complete: true })
  await flushPromises()
  expect(view.findAll('pre code .hljs-keyword')).toHaveLength(1)
})
test('t21_03 公式和流程图更新不重复', async () => {
  const source = '公式 $x^2$\n\n```mermaid\nflowchart LR\n A-->B\n```'
  const view = await render(source)
  await view.setProps({ text: source + '\n' })
  await vi.waitFor(() => expect(view.findAll('svg text')).toHaveLength(1))
  expect(view.findAll('.katex')).toHaveLength(1)
  expect(view.find('script').exists()).toBe(false)
})
test('t21_04 不接受原始 HTML、不可信链接和主动资源', async () => {
  const net = vi.spyOn(globalThis,'fetch')
  const html = await renderMessage('<script>alert(1)</script>\n<iframe src="https://example.com"></iframe>\n![像素](https://example.com/p) [点击](javascript:alert)\n```mermaid\nflowchart LR\nA@{ img: "https://example.com" }\n```', true)
  const root = document.createElement('div')
  root.innerHTML = html
  expect(root.querySelector('script, iframe, [onload], [onclick], img, image, [href], [src]')).toBeNull()
  expect(net).not.toHaveBeenCalled()
})
test('t21_05 复制原始代码而非工具栏', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{ writeText }})
  const view = await render(snippet)
  await view.get('[aria-label="复制代码"]').trigger('click')
  expect(writeText).toHaveBeenCalledWith(code)
})
test('t21_06 折叠再打开原文不变', async () => {
  const view = await render(snippet)
  await view.get('[aria-label="折叠代码"]').trigger('click')
  expect(view.find('pre').exists()).toBe(false)
  await view.get('[aria-label="展开代码"]').trigger('click')
  expect(view.get('pre').element.textContent).toBe(code)
})
test('t21_07 下载后缀只接受安全语言', () => {
  expect(fileName('python')).toBe('snippet.py')
  expect(fileName('../../a.exe')).toBe('snippet.txt')
})

test.each(['1. 步骤\n\n   ```js\n   const x = 1\n     // 缩进\n   ```','> ```js\n> const x = 1\n>   // 缩进\n> ```'])('嵌套围栏保留代码操作 %s',async text=>{
  const page=await render(text)
  expect(page.find('li .snippet, blockquote .snippet').exists()).toBe(true)
  expect(page.get('pre code').element.textContent).toBe('const x = 1\n  // 缩进\n')
  expect(page.get('.hljs-keyword').text()).toBe('const')
  await page.get('[aria-label="折叠代码"]').trigger('click')
  expect(page.find('pre').exists()).toBe(false)
})
