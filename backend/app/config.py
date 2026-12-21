"""从环境变量或后端工作目录的 .env 文件加载应用配置。"""

import re
from pathlib import Path
from typing import Literal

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
    redis_url: SecretStr | None = None
    write_backend: Literal['local', 'minio'] = 'local'
    minio_endpoint: str | None = None
    minio_access_key: SecretStr | None = None
    minio_secret_key: SecretStr | None = None
    minio_bucket: str = 'zhizhou-private'
    minio_secure: bool = True
    storage_root: Path = Path(__file__).resolve().parents[1] / 'storage'
    chroma_root: Path = Path(__file__).resolve().parents[1] / 'chroma'
    batch_bytes: int = 100_000_000
    batch_count: int = 10
    file_mb: dict[str, int] = dict(image=10, document=50, code=5, zip=50, audio=50, video=100)
    max_pixels: int = 25_000_000
    ocr_timeout: float = 30
    media_root: Path = Path(__file__).resolve().parents[1] / '.cache' / 'media'
    verified_vision_model: str | None = None
    verified_image_model: str | None = None
    verified_image_sizes: list[str] = []
    image_download_hosts: list[str] = []
    image_timeout: float = 120
    media_seconds: int = 900
    asr_timeout: float = 600
    archive_count: int = 100
    archive_bytes: int = 200_000_000
    knowledge_bytes: int = 1_000_000_000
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
