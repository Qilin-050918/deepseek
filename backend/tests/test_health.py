"""T01：验证应用启动条件、健康接口和敏感配置隔离。"""

import logging

import pytest
from httpx import ASGITransport, AsyncClient, Response

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch, tmp_path):
    """不读取开发者工作目录里的 .env，也不依赖真实服务凭据。"""
    monkeypatch.chdir(tmp_path)
    for name in ('APP_NAME', 'DATABASE_URL', 'TEST_DATABASE_URL', 'SILICONFLOW_API_KEY', 'TAVILY_API_KEY', 'JWT_SECRET'):
        monkeypatch.delenv(name, raising=False)


async def request_app(path: str) -> Response:
    # 在每条用例设置完环境变量后创建应用，直接发起进程内请求，不占用端口。
    from app.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.get(path)


async def test_t01_02():
    """缺少外部配置时仍可启动并读取接口定义。"""
    response = await request_app("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "AI Agent 聊天助手"


async def test_t01_03():
    """健康接口只返回约定的状态对象。"""
    response = await request_app("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_t01_04(monkeypatch, caplog):
    """确保配置确实读到了假密钥，但配置摘要、响应和日志均未暴露其值。"""
    fake_secret = "test-only-secret-do-not-log"
    monkeypatch.setenv("SILICONFLOW_API_KEY", fake_secret)
    caplog.set_level(logging.DEBUG)

    from app.config import load_settings

    settings = load_settings()
    assert settings.siliconflow_api_key.get_secret_value() == fake_secret
    assert fake_secret not in repr(settings)

    response = await request_app("/api/health")
    assert response.status_code == 200
    assert fake_secret not in response.text
    assert fake_secret not in str(response.headers)
    assert fake_secret not in caplog.text
