from fastapi import APIRouter, Request, Response
from sqlalchemy import update

from app.auth import service
from app.auth.models import LoginSession, User
from app.auth.service import CurrentScope
from app.auth.types import Credentials, PublicUser
from app.db import Database

router = APIRouter(prefix='/api/auth', tags=['身份认证'])


@router.get('/csrf')
async def csrf(request: Request, response: Response):
    return {'csrf_token': request.cookies.get('csrf') or service.issue_csrf(request, response)}


@router.post('/register', status_code=201, response_model=PublicUser)
async def register(data: Credentials, db: Database):
    return await service.register(db, data)


@router.post('/login', response_model=PublicUser)
async def login(request: Request, response: Response, data: Credentials, db: Database):
    user, token = await service.login(request, db, data)
    response.set_cookie('session', token, max_age=service.SESSION_SECONDS, httponly=True,
                        samesite='lax', secure=request.app.state.settings.cookie_secure)
    service.issue_csrf(request, response)
    return user


@router.get('/me', response_model=PublicUser)
async def me(scope: CurrentScope, db: Database):
    return await db.get(User, scope.user_id)


@router.post('/logout', status_code=204)
async def logout(scope: CurrentScope, db: Database, response: Response, request: Request):
    await db.execute(update(LoginSession).where(LoginSession.id == scope.session_id).values(revoked=True))
    await db.commit()
    request.app.state.temporary.close(scope)
    await request.app.state.cache.revoke(scope, service.SESSION_SECONDS + 1)
    response.delete_cookie('session')
    response.delete_cookie('csrf')
