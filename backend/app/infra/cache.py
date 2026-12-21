"""Redis 只提供拒绝信号与短期候选，绝不用缓存授予访问权。"""
import asyncio
import json
from contextlib import asynccontextmanager
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text

from app.auth.types import Scope

# 以 Redis 的时间为准，同一来源的并发请求不能同时抢到最后一个名额。
WINDOW = """
local clock = redis.call('TIME')
local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - 60000)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then return 0 end
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('EXPIRE', KEYS[1], 61)
return 1
"""


class Cache:
    def __init__(self, client=None):
        self.client = client

    @classmethod
    def connect(cls, url):
        if not url:
            return cls()
        return cls(Redis.from_url(url.get_secret_value(), decode_responses=True,
                                  socket_connect_timeout=0.3, socket_timeout=0.3))

    async def close(self):
        if self.client is not None:
            await self.client.aclose()

    async def call(self, method, *args, **kwargs):
        if self.client is None:
            return None
        try:
            async with asyncio.timeout(0.5):
                return await getattr(self.client, method)(*args, **kwargs)
        except (RedisError, OSError, UnicodeError):
            return None

    async def is_revoked(self, scope: Scope) -> bool:
        return bool(await self.call('get', 'zz:revoked:' + scope.session_id))

    async def revoke(self, scope, seconds):
        await self.call('set', 'zz:revoked:' + scope.session_id, '1', ex=seconds)

    async def login(self, client, limit):
        key = 'zz:login:' + sha256(client.encode()).hexdigest()
        result = await self.call('eval', WINDOW, 1, key, limit, uuid4().hex)
        if result is None:
            raise HTTPException(503, '登录限流服务暂不可用，请稍后再试')
        if result != 1:
            raise HTTPException(429, '登录尝试过于频繁，请稍后再试')

    async def cancel(self, run_id):
        await self.call('set', 'zz:stop:' + run_id, '1', ex=1800)

    async def cancelled(self, run_id):
        return await self.call('get', 'zz:stop:' + run_id)

    async def candidates(self, vectors, owner, query, versions):
        # 只缓存 ID 和版本；增删改、待同步状态变化或用户切换都会改变键。
        fingerprint = sha256(json.dumps([owner, query, sorted(versions)]).encode()).hexdigest()
        key = 'zz:recall:' + fingerprint
        raw = await self.call('get', key)
        if raw:
            try:
                pairs = json.loads(raw)
                if isinstance(pairs, list) and len(pairs) <= 5 and all(
                    isinstance(p, list) and len(p) == 2 and isinstance(p[0], str) and type(p[1]) is int for p in pairs
                ):
                    return [tuple(p) for p in pairs]
            except ValueError:
                pass
        hits = await asyncio.to_thread(vectors.query, owner, query)
        if hits:
            await self.call('set', key, json.dumps(hits), ex=60)
        return hits


@asynccontextmanager
async def recovery_owner(sessions, initialize=None):
    """每个进程占一个 MySQL 会话锁；只有没有其他在线进程时才执行冷启动恢复。"""
    async with sessions() as db:
        gate = 'zz:start:' + await db.scalar(text('SELECT DATABASE()'))
        if await db.scalar(text('SELECT GET_LOCK(:key, 60)'), {'key':gate}) != 1:
            raise RuntimeError('无法确认启动恢复锁')
        slot = None
        try:
            try:
                # 串行登记与恢复，避免新进程在恢复完成前接收请求。
                keys = [f'{gate}:{n}' for n in range(16)]
                occupied = [await db.scalar(text('SELECT IS_USED_LOCK(:key)'), {'key':k}) for k in keys]
                if None not in occupied:
                    raise RuntimeError('超出本地运行进程上限')
                key = keys[occupied.index(None)]
                if await db.scalar(text('SELECT GET_LOCK(:key, 0)'), {'key':key}) != 1:
                    raise RuntimeError('无法登记运行进程')
                slot = key
                first = not any(occupied)
                if first and initialize:
                    await initialize()
            finally:
                await db.execute(text('SELECT RELEASE_LOCK(:key)'), {'key':gate})
            yield first
        finally:
            if slot:
                await db.execute(text('SELECT RELEASE_LOCK(:key)'), {'key':slot})
