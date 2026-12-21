"""模式二：只读取本目录生成的隔离凭据，用本地 Python 启动应用。"""
import argparse
import asyncio
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / 'backend'
STATE = BACKEND / '.cache' / 'stack-host'


def configure():
    os.chdir(HERE)
    sys.path.insert(0, str(BACKEND))
    config = dict(line.split('=', 1) for line in (HERE / '.env').read_text('utf8').splitlines()
                  if line.startswith('ZZ_'))
    os.environ.update(
        DATABASE_URL=f"mysql+asyncmy://zz_app:{config['ZZ_DB']}@127.0.0.1:13306/zhizhou_stack",
        JWT_SECRET=config['ZZ_JWT'], FRONTEND_ORIGIN='http://127.0.0.1:18173',
        REDIS_URL=f"redis://:{config['ZZ_REDIS']}@127.0.0.1:16379/0",
        WRITE_BACKEND='minio', MINIO_ENDPOINT='127.0.0.1:19000', MINIO_SECURE='false',
        MINIO_ACCESS_KEY=config['ZZ_ACCESS'], MINIO_SECRET_KEY=config['ZZ_OBJECT'],
        STORAGE_ROOT=str(STATE / 'storage'), CHROMA_ROOT=str(STATE / 'chroma'),
    )
    from scripts.stack_db import check_url
    check_url(os.environ['DATABASE_URL'])


def application():
    from app.main import app
    from fastapi.staticfiles import StaticFiles
    app.mount('/', StaticFiles(directory=HERE.parent / 'frontend/dist', html=True))
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--migrate', action='store_true')
    args = parser.parse_args()
    configure()
    if args.migrate:
        from scripts.stack_db import migrate
        asyncio.run(migrate())
    else:
        import uvicorn
        uvicorn.run(application(), host='127.0.0.1', port=18173)
