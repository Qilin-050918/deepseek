import pytest
from sqlalchemy import select

from app.files.jobs import result_key
from app.files.models import Upload
from app.files.storage import Storage
from test_runs import case
from test_uploads import finished, upload

pytestmark = pytest.mark.asyncio


class CountingStorage(Storage):
    writes = 0
    corrupt = False

    async def put(self, key, data):
        self.writes += 1
        await super().put(key, data)
        if self.corrupt:
            self.path(key).write_bytes(b'corrupt')


async def test_verify_before_switch(case, tmp_path):
    from scripts.migrate_storage import migrate_files
    state = case[3].state
    await finished(case, await upload(case))
    other = await finished(case, await upload(case, data=b'second'))
    target = CountingStorage(tmp_path)
    target.corrupt = True
    async with state.sessions() as db:
        rows = list(await db.scalars(select(Upload).where(Upload.user_id == case[4])))
        assert len(rows) == 2
        assert not await migrate_files(rows, state.files.store, target)
        assert all(row.backend == 'local' for row in rows)
        assert state.files.store.path((await db.get(Upload, other['id'])).key).read_bytes() == b'second'
        target.corrupt = False
        assert not await migrate_files(rows, state.files.store, target)
        assert target.writes == 1  # 预先存在的同名异内容对象不覆盖


async def test_repeat_copy_and_rollback(case, tmp_path):
    from scripts.migrate_storage import copy_verified, migrate_files
    state = case[3].state
    row = await finished(case, await upload(case))
    target = CountingStorage(tmp_path)
    async with state.sessions() as db:
        item = await db.get(Upload, row['id'])
        store = state.files.store
        assert await migrate_files([item], store, target)
        assert item.backend == 'minio' and target.writes == 2
        for key in (item.key, result_key(item)):
            assert await copy_verified(key, store, target)
            assert store.path(key).read_bytes() == target.path(key).read_bytes()
        assert target.writes == 2
        assert await migrate_files([item], target, store, destination='local')
        assert item.backend == 'local'
        assert target.path(item.key).read_bytes() == b'lecture'


async def test_missing_source_must_not_switch(case, tmp_path):
    from scripts.migrate_storage import migrate_files
    state = case[3].state
    item = await finished(case, await upload(case))
    async with state.sessions() as db:
        row = await db.get(Upload, item['id'])
        assert not await migrate_files([row], Storage(tmp_path / 'missing'), CountingStorage(tmp_path))
        assert row.backend == 'local'


async def test_linux_media_tool(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.media import probe
    monkeypatch.setattr(probe, 'platform', 'linux')
    monkeypatch.setattr(probe.Path, 'is_file', lambda p: p.as_posix() == '/usr/bin/ffmpeg')
    work = SimpleNamespace(settings=SimpleNamespace(media_root=tmp_path))
    assert probe.tool(work, 'ffmpeg').as_posix() == '/usr/bin/ffmpeg'


async def test_smoke_route_is_opt_in(monkeypatch):
    import httpx
    from app.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/api/_smoke/stream')).status_code == 404
    from scripts.smoke_app import create_smoke_app
    monkeypatch.delenv('ZZ_ISOLATED_TEST', raising=False)
    with pytest.raises(RuntimeError):
        create_smoke_app()
    monkeypatch.setenv('ZZ_ISOLATED_TEST','1')
    monkeypatch.setenv('DATABASE_URL','mysql+asyncmy://zz_app:' + 'a'*64 + '@db:3306/zhizhou_stack')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_smoke_app()), base_url='http://test') as client:
        events = await client.get('/api/_smoke/stream')
        assert events.text.index('answer.delta') < events.text.index('run.completed')


async def test_only_offline_drill_returns_restored_citation(case):
    from scripts.smoke_app import Offline
    from test_index import library, add
    from test_runs import body, frames
    from app.providers.catalog import Catalog
    from app.providers.types import ModelSpec
    state = case[3].state
    state.provider = Offline()
    state.catalog = Catalog([ModelSpec(alias='offline',label='演练',model_id='local/demo',verified=True,tools=True)], configured=True)
    kb = await library(case)
    doc = await add(case,kb,b'RESTORE-28')
    events = frames(await case[0].post(case[1],json=body(models=['offline'], text='RESTORE-28', kb_id=kb)))
    assert [e['data']['file_id'] for e in events if e['type']=='citation'] == [doc['file_id']]


async def test_standalone_migration_loads_foreign_keys():
    import subprocess
    import sys
    from pathlib import Path
    result = subprocess.run([sys.executable, '-c',
        'from scripts.migrate_storage import Upload; print(len(Upload.metadata.sorted_tables))'],
        cwd=Path(__file__).resolve().parents[1], capture_output=True)
    assert result.returncode == 0, result.stderr[-350:]


async def test_repeat_must_detect_corrupted_active_object(case, tmp_path):
    from scripts.migrate_storage import migrate_files
    state = case[3].state
    item = await finished(case, await upload(case))
    target = CountingStorage(tmp_path)
    async with state.sessions() as db:
        row = await db.get(Upload, item['id'])
        assert await migrate_files([row], state.files.store, target)
        target.path(row.key).write_bytes(b'corrupt')
        assert not await migrate_files([row], state.files.store, target)
        assert target.writes == 2 and row.backend == 'minio'


async def test_demo_rejects_wrong_project(monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('deployment', Path(__file__).resolve().parents[2]/'deploy/local.py')
    deployment = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deployment)
    with pytest.raises(RuntimeError):
        deployment.verify_web('other', '127.0.0.1:18080')
    with pytest.raises(RuntimeError):
        deployment.verify_web('zhizhou10', '0.0.0.0:18080')
