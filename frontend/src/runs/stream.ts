import type { RunEvent } from './types'

export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<RunEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  const lastSeq = new Map<string, number>()
  let buffer = ''
  let finished = false
  try {
    while (!finished) {
      const { value, done } = await reader.read()
      finished = done
      // 同时保留未解完的字节和未收齐的帧。结束时处理未带空行的末帧。
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = done ? '' : frames.pop()!
      for (const frame of frames) {
        const payload = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.replace(/^data: ?/, '')).join('\n')
        if (!payload) continue
        const event: RunEvent = JSON.parse(payload)
        if (!event.run_id || !Number.isSafeInteger(event.seq) || event.seq < 1 || !event.type || !event.data) {
          throw new Error('事件格式异常')
        }
        if (event.seq <= (lastSeq.get(event.run_id) ?? 0)) continue
        lastSeq.set(event.run_id, event.seq)
        yield event
      }
    }
  } finally {
    if (!finished) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export function appendDelta(answers: Record<string, string>, event: RunEvent) {
  const id = event.candidate_id
  if (event.type === 'answer.delta' && id && typeof event.data.text === 'string') {
    answers[id] = (answers[id] ?? '') + event.data.text
  }
}
