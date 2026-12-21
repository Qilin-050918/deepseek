"""首次启动时生成此目录专用的随机配置，从不覆盖旧文件或输出密码。"""
import os
import secrets
from pathlib import Path

path = Path(__file__).resolve().with_name('.env')
if path.exists():
    raise SystemExit('配置已存在，保持原样；请直接使用已有配置。')
with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf8') as f:
    for name in ('ROOT', 'DB', 'REDIS', 'ACCESS', 'OBJECT', 'JWT'):
        f.write(f'ZZ_{name}={secrets.token_hex(10 if name == "ACCESS" else 32)}\n')
print('已生成 deploy/.env；请私下保管，不要提交或重新生成。')
