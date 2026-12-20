"""只压缩早期完整问答；模型的精确计费量以服务商返回值为准。"""
import hashlib
import json

from app.agents.state import TaskContext
from app.memory.models import Summary
from app.providers.types import Message


def thread_id(ctx: TaskContext) -> str:
    return ':'.join((ctx.scope.user_id, ctx.chat.id, ctx.run.body.get('parent_id') or 'root', ctx.candidate_id))


def cost(messages: list[Message]) -> int:
    # 无需下载分词器。UTF-8 字节数加消息开销作保守上界，不作实际用量展示。
    return sum(8 + len(m['content'].encode()) for m in messages)


def summarize(messages: list[Message], size: int) -> str:
    # 本地摘录，不为压缩历史额外发出付费请求，也不提升用户文本的指令权限。
    labels = {'user': '问', 'assistant': '答'}
    extracts = [labels[m['role']] + '：' + m['content'][:64] for m in messages]
    return ('早期对话摘要（节选）：' + '；'.join(extracts)).encode()[:size].decode(errors='ignore')


async def cached_summary(ctx, older, size):
    if ctx.temporary or ctx.sessions is None:
        return summarize(older, size)
    raw = json.dumps([ctx.chat.id, ctx.version_ids[:len(older)], older, size], ensure_ascii=False)
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    async with ctx.sessions.begin() as db:
        entry = await db.get(Summary, ctx.chat.id)
        if entry and entry.fingerprint == fingerprint:
            return entry.text
        text = summarize(older, size)
        if entry is None:
            entry = Summary(chat_id=ctx.chat.id)
            db.add(entry)
        entry.fingerprint, entry.covered, entry.text = fingerprint, len(older), text
        return text


async def build_context(ctx: TaskContext, window: int, reserved: int) -> list[Message]:
    available = window - reserved
    if available < 0:
        raise ValueError('当前问题超过模型窗口')
    messages = ctx.history
    if cost(messages) <= available:
        return messages
    start, used = len(messages), 0
    while start >= 2:
        pair = messages[start - 2:start]
        if [m['role'] for m in pair] != ['user', 'assistant'] or used + cost(pair) > available:
            break
        used += cost(pair)
        start -= 2
    recent = messages[start:]
    if not recent:
        # 最后一轮也装不下时宁可显式保留尾部，不拿最早的摘录冒充近期上下文。
        ctx.warning = '最近一轮超出窗口，已截取问答末尾。'
        if available < 24 or len(messages) < 2:
            return []
        question, answer = messages[-2:]
        space = available - 16
        q_size = min(len(question['content'].encode()), space // 2)
        a_size = min(len(answer['content'].encode()), space - q_size)
        q_size = space - a_size
        return [{'role': m['role'], 'content': m['content'].encode()[-size:].decode(errors='ignore')}
                for m, size in ((question, q_size), (answer, a_size)) if size > 0]
    size = min(2048, available - used - 8)
    if size >= 48 and start:
        try:
            summary = await cached_summary(ctx, messages[:start], size)
            return [{'role': 'user', 'content': summary}, *recent]
        except Exception:
            ctx.warning = '历史摘要不可用，已改用最近的完整问答。'
    else:
        ctx.warning = '上下文空间不足，部分早期消息未发送。'
    return recent
