// 只连接本机。按收到网络块的时间计时，而不是解析同一个块两行的时间。
import assert from 'node:assert/strict'

const port = process.env.ZZ_WEB_PORT ?? '18080'
assert.match(port, /^18\d{3}$/)
const url = `http://127.0.0.1:${port}`
async function get(path) {
  return fetch(url + path, { redirect: 'error', signal: AbortSignal.timeout(15000) })
}
const page = await get('/')
assert.equal(page.status, 200)
assert.match(await page.text(), /id="app"/)
const health = await get('/api/health')
assert.equal(health.status, 200)
assert.equal((await health.json()).status, 'ok')
const start = performance.now()
const stream = await get('/api/_smoke/stream')
if (process.argv.includes('--normal')) {
  assert.equal(stream.status, 404)
  console.log('普通配置：前端与健康检查 200，测试端点 404')
} else {
  assert.equal(stream.status, 200)
  assert.match(stream.headers.get('content-type') ?? '', /^text\/event-stream/)
  let firstDeltaAt, completedAt, buffer = ''
  const decoder = new TextDecoder('utf-8', { fatal: true })
  for await (const chunk of stream.body) {
    const received = performance.now() - start
    buffer += decoder.decode(chunk, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop()
    for (const line of lines) {
      if (!line.startsWith('data:')) continue
      const event = JSON.parse(line.slice(5))
      if (event.type === 'answer.delta') {
        assert.equal(event.data.text, '首段')
        firstDeltaAt ??= received
      } else if (event.type === 'run.completed') completedAt ??= received
    }
  }
  assert.equal((buffer + decoder.decode()).trim(), '')
  assert.ok(firstDeltaAt < completedAt, '首段与终态没有分开到达，请检查代理缓冲')
  console.log(`隔离配置：健康检查 200，首段 ${Math.round(firstDeltaAt)}ms，终态 ${Math.round(completedAt)}ms`)
}
