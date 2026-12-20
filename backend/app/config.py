"""从环境变量或后端工作目录的 .env 文件加载应用配置。"""

import re
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore"
    )

    app_name: str = "AI Agent 聊天助手"
    database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    jwt_secret: SecretStr | None = None
    login_limit: int = 10
    cookie_secure: bool = False
    frontend_origin: str = 'http://127.0.0.1:5173'
    siliconflow_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    pdf_font: Path = Path('C:/Windows/Fonts/NotoSansSC-VF.ttf')
    model_catalog: Path = Path(__file__).resolve().parents[1] / 'models.example.toml'

    def require_test_url(self) -> SecretStr:
        """仅允许项目本机测试连接，不回退到开发库或接受覆盖库名的参数。"""
        url = self.test_database_url
        if not url or not re.fullmatch(
            r'mysql\+asyncmy://agent_test:(?:[A-Za-z0-9._~-]|%[0-9a-fA-F]{2})+'
            r'@127\.0\.0\.1:3306/agent_chat_test',
            url.get_secret_value(),
        ):
            raise ValueError('TEST_DATABASE_URL 必须使用本机 agent_test 专用账号和 agent_chat_test 库')
        return url


def load_settings() -> Settings:
    return Settings()
