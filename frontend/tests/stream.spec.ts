import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, test, vi } from 'vitest'
import App from '../src/App.vue'
import { api } from '../src/api'
import { useSession } from '../src/auth/session'
import { createAppRouter } from '../src/router'
import { readEvents, appendDelta } from '../src/runs/stream'

const encoder = new TextEncoder()
function frame(seq: number, text: string, candidate = 'a', run = 'r1') {
  return `data: ${JSON.stringify({ run_id: run, seq, candidate_id: candidate, type: 'answer.delta', data: { text } })}\n\n`
}
async function decode(bytes: Uint8Array[]) {
  const stream = new ReadableStream<Uint8Array>({ start(controller) {
    bytes.forEach(b => controller.enqueue(b))
    controller.close()
  } })
  const events = []
  for await (const event of readEvents(stream)) events.push(event)
  return events
}

test('t07_01 一个块里多帧按顺序到达', async () => {
  const events = await decode([encoder.encode(frame(1, '你') + frame(2, '好'))])
  expect(events.map(e => e.seq)).toEqual([1, 2])
})

test('t07_02 逐字节分割 UTF-8 仍然完整', async () => {
  const bytes = encoder.encode(frame(1, '你好'))
  expect((await decode(Array.from(bytes, b => Uint8Array.of(b))))[0].data.text).toBe('你好')
})

test('t07_03 拆开的 CRLF、多行 data 和没有空行的末帧', async () => {
  const first = frame(1, '甲').replace(',"seq"', ',\ndata: "seq"').replaceAll('\n', '\r\n')
  const bytes = encoder.encode(': 心跳\r\n' + first + frame(2, '乙').trimEnd())
  const events = await decode(Array.from(bytes, b => Uint8Array.of(b)))
  expect(events.map(e => e.data.text)).toEqual(['甲', '乙'])
})

test('t07_04 同组序号去重，不吞掉第二组相同序号', async () => {
  const events = await decode([encoder.encode(frame(1, '一次') + frame(1, '一次') + frame(1, '另一组', 'a', 'r2'))])
  expect(events.map(e => e.data.text)).toEqual(['一次', '另一组'])
})

test('t07_05 候选交错返回时不串字', async () => {
  const answers = {}
  const events = await decode([encoder.encode(frame(1, '你') + frame(2, '再', 'b') + frame(3, '好') + frame(4, '见', 'b'))])
  for (const event of events) appendDelta(answers, event)
  expect(answers).toEqual({ a: '你好', b: '再见' })
})

enableAutoUnmount(afterEach)
afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

const start = 'data: {"run_id":"r1","seq":1,"type":"run.started","data":{"effort":"off"}}\n\n'
const first = start + frame(2, '你好')
const snapshot = {
  id: 'r1', chat_id: 'chat', candidate_id: 'a', answer: '你好', status: 'cancelled', seq: 3,
  input: { request_id: 'old', text: '问候', models: ['local'], effort: 'auto', parent_id: null, confirmed: true },
  head_id: null, error: null,
}

async function page(lookup?: (path: string) => unknown) {
  const calls: string[] = []
  const owners: unknown[] = []
  api.defaults.adapter = async config => {
    const path = api.getUri(config)
    calls.push(`${config.method} ${path}`)
    if (path === '/api/conversations') owners.push(config.headers.get('X-Workspace-User'))
    const data = lookup?.(path) ?? new Map<string, unknown>([
      ['/api/health', { status: 'ok' }], ['/api/auth/csrf', { csrf_token: 'csrf' }],
      ['/api/conversations', { id: 'chat' }], ['/api/runs/r1/cancel', snapshot], ['/api/runs/r1', snapshot],
      ['/api/models', { models: [{ alias: 'local', label: '离线', enabled: true, efforts: ['auto'] }] }],
      ['/api/models/resolve', { answer: 'local', router: 'local', effort: 'off' }],
    ]).get(path)
    if (!data) throw new Error(path)
    return { config, data, status: 200, headers: {}, statusText: 'OK' }
  }
  const pinia = createPinia()
  useSession(pinia).user = { id: 'u1', username: '甲' }
  const router = createAppRouter(createMemoryHistory(), pinia)
  await router.push('/')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, calls, owners }
}

async function submit() {
  const { wrapper, calls, owners } = await page()
  await wrapper.get('textarea').setValue('问候')
  expect(wrapper.get('[aria-label=发送]').attributes('disabled')).toBeDefined()
  await wrapper.get('[aria-controls=model-notice]').trigger('click')
  await wrapper.get('[aria-label=确认并预检]').trigger('click')
  await flushPromises()
  await wrapper.get('[aria-label=发送]').trigger('click')
  await flushPromises()
  return { wrapper, calls, owners }
}

function slowStream() {
  let controller: ReadableStreamDefaultController<Uint8Array>
  const fetch = vi.fn((_url: string, init: RequestInit) => {
    const stream = new ReadableStream<Uint8Array>({ start(c) {
      controller = c
      c.enqueue(encoder.encode(first))
      init.signal?.addEventListener('abort', () => c.error(new Error('读取已取消')))
    } })
    return Promise.resolve(new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } }))
  })
  vi.stubGlobal('fetch', fetch)
  return { fetch, finish() {
    controller.enqueue(encoder.encode('data: {"run_id":"r1","seq":3,"type":"run.completed","data":{"head_id":"v2"}}\n\n'))
    controller.close()
  } }
}

test('t07_06 首次发送自动建会话并在流结束前展示首段', async () => {
  const { fetch, finish } = slowStream()
  const { wrapper } = await submit()
  expect(fetch).toHaveBeenCalledTimes(1)
  const [url, init] = fetch.mock.calls[0]
  expect(url).toBe('/api/conversations/chat/runs')
  expect(init.headers).toMatchObject({ 'X-CSRF-Token': 'csrf' })
  expect(JSON.parse(String(init.body))).toMatchObject({ text: '问候', models: ['local'], confirmed: true })
  expect(wrapper.find('h1').exists()).toBe(false)
  expect(wrapper.get('[data-position=bottom]').get('textarea').element.value).toBe('')
  expect(wrapper.get('[aria-label=消息记录]').text()).toContain('你好')
  expect(wrapper.find('[aria-label=停止生成]').exists()).toBe(true)
  finish()
  await flushPromises()
  expect(wrapper.find('[aria-label=停止生成]').exists()).toBe(false)
})

test('t07_07 双击停止仅发一个独立取消请求，保留部分回答', async () => {
  const { fetch } = slowStream()
  const { wrapper, calls } = await submit()
  const stop = wrapper.get('[aria-label=停止生成]')
  await Promise.all([stop.trigger('click'), stop.trigger('click')])
  await flushPromises()
  expect(fetch.mock.calls[0][1].signal?.aborted).toBe(true)
  expect(calls.filter(c => c === 'post /api/runs/r1/cancel')).toHaveLength(1)
  expect(wrapper.text()).toContain('已停止')
  expect(wrapper.text()).toContain('你好')
})

test('t07_08 重复请求快照与刷新都不自动重发，浏览器不存正文', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json(snapshot))
  vi.stubGlobal('fetch', fetch)
  const { wrapper } = await submit()
  expect(wrapper.text()).toContain('已停止')
  expect(JSON.stringify(sessionStorage)).not.toMatch(/你好|问候/)
  wrapper.unmount()
  const next = await page()
  expect(next.calls).toContain('get /api/runs/r1')
  expect(next.calls.filter(c => c.startsWith('post'))).toEqual([])
  expect(next.wrapper.get('[aria-label=消息记录]').text()).toContain('你好')
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('t07_09 失败保留记录，用户重试才会发新编号', async () => {
  const failed = first + 'data: {"run_id":"r1","seq":3,"type":"run.failed","data":{"message":"服务繁忙"}}\n\n'
  const fetch = vi.fn().mockResolvedValueOnce(new Response(failed, { headers: { 'Content-Type': 'text/event-stream' } }))
    .mockResolvedValueOnce(Response.json({ ...snapshot, id: 'r2', status: 'completed', answer: '重试成功' }))
  vi.stubGlobal('fetch', fetch)
  const { wrapper } = await submit()
  expect(fetch).toHaveBeenCalledTimes(1)
  await wrapper.get('[aria-label=重试生成]').trigger('click')
  await flushPromises()
  const inputs = fetch.mock.calls.map(([, init]) => JSON.parse(init.body))
  expect(inputs).toHaveLength(2)
  expect(inputs[0].request_id).toBeTruthy()
  expect(inputs[1].request_id).not.toEqual(inputs[0].request_id)
  expect(inputs[1].text).toBe('问候')
  expect(wrapper.text()).toContain('服务繁忙')
  expect(wrapper.text()).toContain('重试成功')
})

test('t07_06 建会话和生成绑定当前工作区身份', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json(snapshot))
  vi.stubGlobal('fetch', fetch)
  const { owners } = await submit()
  expect(owners).toEqual(['u1'])
  expect(fetch.mock.calls[0][1].headers['X-Workspace-User']).toBe('u1')
})

test('t07_08 首帧到达前刷新，用会话和请求编号查询，不再发送', async () => {
  const fetch = vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_, reject) => {
    init.signal?.addEventListener('abort', () => reject(new Error('页面已关闭')))
  }))
  vi.stubGlobal('fetch', fetch)
  const { wrapper } = await submit()
  const request = JSON.parse(String(fetch.mock.calls[0][1].body))
  const lookup = `/api/conversations/chat/runs/by-request/${request.request_id}`
  wrapper.unmount()
  const next = await page(path => path === lookup ? { ...snapshot, input: request } : undefined)
  expect(next.calls).toContain('get ' + lookup)
  expect(next.wrapper.text()).toContain('已停止')
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('t07_08 查询暂时失败时不误报中断，仍能停止并重新取得状态', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ ...snapshot, status: 'running' }))
  vi.stubGlobal('fetch', fetch)
  const { wrapper } = await submit()
  api.defaults.adapter = async () => { throw new Error('暂时断网') }
  await vi.waitFor(() => expect(wrapper.find('[role=alert]').exists()).toBe(true), { timeout: 2500 })
  expect(wrapper.find('[aria-label=停止生成]').exists()).toBe(true)
  expect(wrapper.find('[aria-label=重试生成]').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('生成中断')
  api.defaults.adapter = async config => ({ config, data: snapshot, headers: {}, status: 200, statusText: '' })
  await wrapper.get('[aria-label=重新查询]').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('已停止')
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('t07_08 拒绝受理的请求不留下无效的刷新编号', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ message: '未受理' }, { status: 422 })))
  const { wrapper } = await submit()
  expect(wrapper.text()).toContain('未受理')
  wrapper.unmount()
  const next = await page()
  expect(next.calls.some(c => c.includes('/runs/'))).toBe(false)
})

test('刷新已结束会话以服务端选中路径为准，恢复版本和绑定模型', async () => {
  sessionStorage.setItem('active-run:u1', JSON.stringify({ chat: 'chat', ids: ['r1'] }))
  const { wrapper } = await page(path => {
    if (path === '/api/runs/r1') return { ...snapshot, status: 'completed', head_id: 'old' }
    if (path === '/api/models') return { models: ['local', 'bound'].map(alias => ({ alias, enabled: true, efforts: ['auto'] })) }
    if (path === '/api/conversations/chat/history') return { id: 'chat', model_alias: 'bound', head_id: 'new', turns: [
      { ...snapshot, id: 'r2', status: 'completed', head_id: 'new', answer: '当前选中回答', versions: ['old', 'new'] },
    ] }
  })
  expect(wrapper.get('.answer').text()).toBe('当前选中回答')
  expect(wrapper.findAll('[aria-label=回答版本] option')).toHaveLength(2)
  expect((wrapper.get('[aria-label=选择模型]').element as HTMLSelectElement).value).toBe('bound')
})

test('恢复已有运行收到 404 时清除失效书签并允许发起新对话', async () => {
  sessionStorage.setItem('active-run:u1', JSON.stringify({ chat: 'chat', ids: ['removed'] }))
  const { wrapper } = await page(path => {
    if (path === '/api/runs/removed') throw { response: { status: 404 } }
  })
  expect(sessionStorage.getItem('active-run:u1')).toBeNull()
  expect(wrapper.find('[aria-label=重新查询]').exists()).toBe(false)
})

test('t07_08 无法确认旧运行时可显式新建会话而不重复发送', async () => {
  const fetch = vi.fn().mockRejectedValue(new Error('暂时失联'))
  vi.stubGlobal('fetch', fetch)
  const { wrapper, calls } = await submit()
  expect(wrapper.find('[aria-label=重新查询]').exists()).toBe(true)
  await wrapper.get('[aria-label=新建对话]').trigger('click')
  await flushPromises()
  expect(calls.filter(c => c === 'post /api/conversations')).toHaveLength(2)
  expect(wrapper.find('h1').exists()).toBe(true)
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('t07_08 多轮刷新恢复失败记录、成功回答与实际用量', async () => {
  const failed = { ...snapshot, status: 'failed', error: '上次服务繁忙' }
  const success = { ...snapshot, id: 'r2', status: 'completed', answer: '再次成功', effort: 'high',
    usage: { total_tokens: 23 }, input: { ...snapshot.input, request_id: 'second' } }
  const fetch = vi.fn().mockResolvedValueOnce(Response.json(failed)).mockResolvedValueOnce(Response.json(success))
  vi.stubGlobal('fetch', fetch)
  const { wrapper } = await submit()
  await wrapper.get('[aria-label=重试生成]').trigger('click')
  await flushPromises()
  wrapper.unmount()
  const next = await page(path => path === '/api/runs/r1' ? failed : path === '/api/runs/r2' ? success : undefined)
  expect(next.wrapper.text()).toContain('上次服务繁忙')
  expect(next.wrapper.text()).toContain('再次成功')
  await next.wrapper.get('[aria-controls=trace]').trigger('click')
  expect(next.wrapper.get('#trace').text()).toContain('23')
  expect(next.wrapper.get('#trace').text()).not.toContain('未提供')
  expect(fetch).toHaveBeenCalledTimes(2)
})

const prior = {...snapshot,id:'p',status:'completed',head_id:'v'}
const failedAttempt = {...snapshot,id:'failed',status:'failed',head_id:'v',input:{...snapshot.input,request_id:'f',parent_id:'v'}}
const group = {...snapshot,id:'group',status:'completed',head_id:'v',input:{...snapshot.input,request_id:'g',parent_id:'v',models:['local','b']},
  candidates:[{id:'a',alias:'local',status:'completed',answer:'甲'},{id:'b',alias:'b',status:'completed',answer:'乙'}]}
test.each([true,false])('刷新待采用对比，保留追问并选对组，前面有失败尝试：%s',async withFailure=>{
  sessionStorage.setItem('active-run:u1',JSON.stringify({chat:'chat',ids:withFailure?['p','failed','group']:['p','group']}))
  let chosen=false
  const adopted={...group,adopted_id:'b',answer:'乙',head_id:'chosen'}
  const {wrapper,calls}=await page(path=>{
    if(path==='/api/runs/group/adopt/b') {chosen=true;return adopted}
    if(path==='/api/conversations/chat/history') return {id:'chat',turns:[prior,chosen?adopted:group],head_id:chosen?'chosen':'v'}
    return [prior,failedAttempt,group].find(row=>path==='/api/runs/'+row.id)
  })
  await wrapper.get('textarea').setValue('追问草稿')
  await wrapper.get('[aria-label="采用 b"]').trigger('click')
  await flushPromises()
  expect(calls.filter(c=>c.includes('/adopt/'))).toEqual(['post /api/runs/group/adopt/b'])
  expect(wrapper.get('textarea').element.value).toBe('追问草稿')
})
test('刷新遇到运行中，轮询结束恢复会话固定档位',async()=>{
  sessionStorage.setItem('active-run:u1',JSON.stringify({chat:'chat',ids:['r1']}))
  let n=0
  const {wrapper}=await page(path=>{
    if(path==='/api/models') return {models:[{alias:'local',enabled:true,efforts:['auto']},{alias:'b',enabled:true,efforts:['auto','high']}]}
    if(path==='/api/runs/r1')return {...snapshot,status:n++===0?'running':'cancelled'}
    if(path==='/api/conversations/chat/history')return {id:'chat',turns:[],head_id:null,model_alias:'b',effort:'high'}
  })
  await vi.waitFor(()=>expect(n).toBe(2),{timeout:2500})
  await flushPromises()
  expect((wrapper.get('[aria-label=选择模型]').element as HTMLSelectElement).value).toBe('b')
  expect((wrapper.get('[aria-label=思考强度]').element as HTMLSelectElement).value).toBe('high')
})
