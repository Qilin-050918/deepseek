import asyncio
import secrets

from functools import cache
from time import time as now
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import LoginSession, User
from app.auth.types import Credentials, Scope
from app.db import Database

SESSION_SECONDS = 1800

hasher = PasswordHasher()


async def register(db: AsyncSession, data: Credentials) -> User:
    password_hash = await asyncio.to_thread(hasher.hash, data.password.get_secret_value())
    user = User(username=data.username, password_hash=password_hash)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if exc.orig.args[0] == 1062:  # MySQL 唯一键冲突，并发注册也只能写入一条
            raise HTTPException(409, '用户名已存在') from None
        raise
    return user


def issue_csrf(request: Request, response: Response) -> str:
    token = secrets.token_urlsafe(32)
    response.set_cookie('csrf', token, httponly=True, samesite='lax',
                        secure=request.app.state.settings.cookie_secure)
    return token


async def protect_writes(request: Request, response: Response) -> None:
    response.headers['Cache-Control'] = 'no-store'
    if request.method in {'GET', 'HEAD', 'OPTIONS'}:
        return
    origin = request.headers.get('origin')
    cookie = request.cookies.get('csrf', '')
    header = request.headers.get('x-csrf-token', '')
    if (origin != request.app.state.settings.frontend_origin or not cookie
            or not secrets.compare_digest(cookie.encode(), header.encode())):
        raise HTTPException(403, '请求来源或安全令牌无效，请重试')


def signing_key(request: Request) -> str:
    secret = request.app.state.settings.jwt_secret
    if not secret or len(secret.get_secret_value().encode()) < 32:
        raise HTTPException(503, '登录服务尚未配置')
    return secret.get_secret_value()


@cache
def dummy_hash() -> str:
    return hasher.hash('no-user')


def valid_password(user: User | None, password: str) -> bool:
    # 用户不存在时仍做一次验证，且使用同一个错误提示。
    try:
        hasher.verify(user.password_hash if user else dummy_hash(), password)
    except VerifyMismatchError:
        return False
    return user is not None


async def limit_login(request: Request) -> None:
    # 单进程开发环境：滑动窗口按连接来源统计，不接受用户指定的 IP。
    state = request.app.state
    client = request.client.host if request.client else 'local'
    if state.cache.client is not None:
        await state.cache.login(client, state.settings.login_limit)
        return
    current = now()
    recent = [t for t in state.login_attempts.get(client, ()) if current - t < 60]
    if len(recent) >= state.settings.login_limit:
        raise HTTPException(429, '登录尝试过于频繁，请稍后再试')
    state.login_attempts[client] = [*recent, current]


async def login(request: Request, db: AsyncSession, data: Credentials) -> tuple[User, str]:
    await limit_login(request)
    key = signing_key(request)
    user = await db.scalar(select(User).where(User.username == data.username))
    if not await asyncio.to_thread(valid_password, user, data.password.get_secret_value()):
        raise HTTPException(401, '用户名或密码错误')
    session = LoginSession(user_id=user.id, expires_at=int(now()) + SESSION_SECONDS)
    db.add(session)
    await db.flush()
    token = jwt.encode({'sub': user.id, 'sid': session.id, 'exp': session.expires_at}, key, algorithm='HS256')
    await db.commit()
    return user, token


async def require_scope(request: Request, db: Database) -> Scope:
    unauthorized = HTTPException(401, '请重新登录')
    token = request.cookies.get('session')
    if not token:
        raise unauthorized
    try:
        payload = jwt.decode(token, signing_key(request), algorithms=['HS256'],
                             options={'require': ['sub', 'sid', 'exp']})
    except jwt.InvalidTokenError:
        raise unauthorized from None
    scope = Scope(payload['sub'], payload['sid'])
    if await request.app.state.cache.is_revoked(scope):
        raise unauthorized
    session = await db.get(LoginSession, payload['sid'])
    if (not session or session.user_id != payload['sub'] or session.revoked
            or session.expires_at <= now() or payload['exp'] <= now()):
        raise unauthorized
    # 标签页共享 Cookie。页面显示的身份只用作前置条件，不用来确定资源所有者。
    expected = request.headers.get('X-Workspace-User')
    if expected is not None and expected != session.user_id:
        raise HTTPException(409, '登录账号已切换，请刷新并重新确认身份')
    return Scope(session.user_id, session.id)


CurrentScope = Annotated[Scope, Depends(require_scope)]
