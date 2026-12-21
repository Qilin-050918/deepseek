"""单进程临时运行。只持有当前登录会话拥有的数据；绝不回退为普通会话。"""
from dataclasses import dataclass, field
from time import monotonic

from fastapi import HTTPException

from app.auth.types import Scope
from app.chat.models import Conversation
from app.chat.types import Chat
from app.runs.models import Run, new_id
from app.runs.types import Event


@dataclass
class TemporaryChat:
    scope: Scope
    chat: Conversation
    touched: float = field(default_factory=monotonic)
    history: list = field(default_factory=list)
    runs: dict = field(default_factory=dict)

    def begin(self, body, catalog):
        self.touched = monotonic()
        payload = body.model_dump(mode='json')
        for run, snapshot in self.runs.values():
            if run.request_id == payload['request_id']:
                if run.body != payload:
                    raise HTTPException(409, '请求编号已用于其他内容')
                return run, snapshot
        if any(run.status == 'running' for run, _ in self.runs.values()):
            raise HTTPException(409, '已有回答正在生成')
        if payload['parent_id'] != self.chat.head_id or body.regenerate_id:
            raise HTTPException(409, '临时会话版本无效')
        try:
            effort = 'auto' if body.output == 'image' else catalog.for_chat(body.models[0], body.effort, text=body.text).effort
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        run = Run(id=new_id(), chat_id=self.chat.id, user_id=self.scope.user_id, request_id=payload['request_id'],
                  body=payload, status='running', seq=0)
        self.runs[run.id] = (run, dict(id=run.id, chat_id=self.chat.id, candidate_id=new_id(), input=payload,
            status='running', seq=0, effort=effort, answer='', head_id=self.chat.head_id,
            trace=[], usage=None, error=None))
        return run, None

    def record(self, run_id, kind, data):
        run, saved = self.runs[run_id]
        if run.status != 'running':
            return saved['terminal']
        if kind == 'run.completed':
            if saved['answer'].strip():
                self.chat.head_id = saved['head_id'] = new_id()
                self.history.extend([{'role': 'user', 'content': run.body['text']},
                                     {'role': 'assistant', 'content': saved['answer']}])
                data = {'head_id': self.chat.head_id}
            else:
                kind, data = 'run.failed', {'message': '模型没有返回有效正文'}
        self.touched = monotonic()
        run.seq += 1
        saved['seq'] = run.seq
        event = Event(run_id=run_id, seq=run.seq, type=kind, data=data,
                      candidate_id=None if kind.startswith('run.') else saved['candidate_id'])
        if kind == 'answer.delta':
            saved['answer'] += data['text']
        elif kind == 'usage':
            saved['usage'] = data
        elif kind in ('run.completed', 'run.cancelled', 'run.failed'):
            run.status = saved['status'] = kind.split('.')[1]
            saved['error'] = data.get('message')
            saved['terminal'] = event
        elif kind != 'run.started':
            saved['trace'].append(event.model_dump())
        return event


class TemporaryStore:
    def __init__(self, stops):
        self.stops = stops
        self.chats = {}

    def create(self, scope):
        chat = Conversation(id=new_id(), user_id=scope.user_id, mode='single')
        self.chats[chat.id] = TemporaryChat(scope, chat)
        return Chat(id=chat.id, temporary=True, mode='single', head_id=None, kb_id=None)

    def get(self, scope, chat_id):
        self.expire(monotonic())
        item = self.chats.get(chat_id)
        if item and item.scope != scope:
            raise HTTPException(404, '会话不存在')
        return item

    def find(self, scope, run_id):
        self.expire(monotonic())
        return next((c for c in self.chats.values() if c.scope == scope and run_id in c.runs), None)

    def close(self, scope, chat_id=None):
        for key, item in list(self.chats.items()):
            if item.scope == scope and (chat_id is None or key == chat_id):
                for run_id in item.runs:
                    if stop := self.stops.get(run_id):
                        stop.set()
                if cleanup := getattr(self, 'cleanup', None):
                    cleanup(key)
                item.history.clear()
                item.runs.clear()
                del self.chats[key]

    def expire(self, now):
        for key, item in list(self.chats.items()):
            if now >= item.touched + 1800:
                self.close(item.scope, key)
