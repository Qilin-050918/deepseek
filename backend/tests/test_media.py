"""Windows 本地联调：工具和模型均来自 backend/.cache/media，不联网下载。"""
import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import load_settings
from test_runs import case
from test_uploads import finished, upload


@pytest.fixture
def settings():
    return load_settings()


def make_media(folder, ext, settings, voice=False):
    target = folder / ('sample.' + ext)
    args = [settings.media_root / 'ffmpeg/ffmpeg.exe', '-v','error','-nostdin']
    if ext in ('mp4', 'mov'):
        args += ['-f','lavfi','-i','color=c=blue:s=160x96:r=8:d=2']
    if ext not in ('mp4', 'mov') or voice:
        args += ['-f','lavfi','-i','sine=frequency=400:duration=2']
    subprocess.run([*args, target], timeout=15, check=True)
    return target


@pytest.mark.parametrize('ext', ['wav', 'mp3', 'm4a', 'mp4', 'mov'])
def test_t19_01(tmp_path, settings, ext):
    from app.media.probe import probe
    path = make_media(tmp_path, ext, settings)
    info = probe(path)
    assert info.audio == (ext not in ('mp4','mov'))
    assert info.video == (ext in ('mp4','mov'))
    assert 1.95 <= info.duration <= 2.1


def test_t19_02(settings):
    from app.media.probe import check_duration
    from fastapi import HTTPException
    check_duration(900, settings)
    with pytest.raises(HTTPException) as error:
        check_duration(901, settings)
    assert error.value.status_code == 413


def test_t19_03():
    from app.media.transcribe import timeline
    hits = timeline([(2, 3.2, '乙'), (0, 1, '甲'), (3.3, 4, '界外')], 3)
    assert [h.text for h in hits] == ['甲', '乙']
    assert [h.locator for h in hits] == ['音轨 00:00.000–00:01.000', '音轨 00:02.000–00:03.000']


@pytest.mark.parametrize('sound', [False,True], ids=['t19_04','t19_05'])
def test_video(tmp_path, settings, monkeypatch, sound):
    from app.media import video
    from app.media.work import Work
    from app.files.extract import Segment
    calls = []
    path = make_media(tmp_path, 'mp4', settings, sound)
    monkeypatch.setattr(video, 'transcribe', lambda *args: calls.append(1) or [Segment('语音', '音轨 00:00.500–00:01.100')])
    hits = video.analyse_video(path, Work(settings))
    assert len(calls) == int(sound)
    assert 0 < sum(h.locator.startswith('画面') for h in hits) <= 12
    times = [h.locator.split(' ')[1].split('–')[0] for h in hits]
    assert times == sorted(times)
    assert any('偏蓝' in h.text for h in hits)


@pytest.mark.asyncio
async def test_t19_06(case, monkeypatch):
    jobs = case[3].state.files
    original = jobs.parse
    def slow(path, name, work):
        if name == 'slow.txt':
            work.run([sys.executable,'-I','-c','import time;time.sleep(25)'])
        return original(path, name, work)
    monkeypatch.setattr(jobs, 'parse', slow)
    item = await upload(case, 'slow.txt')
    key = item['id']
    async with asyncio.timeout(3):
        while key not in jobs.workers or not jobs.workers[key].process:
            await asyncio.sleep(.01)
    child = jobs.workers[key].process
    other = await upload(case)
    try:
        assert (await case[0].post(f'/api/files/{key}/cancel')).is_success
        assert child.poll() is not None
        await finished(case, other)
        assert not list(jobs.store.root.glob('*.part'))
    finally:
        if child.poll() is None:
            child.kill()


@pytest.mark.asyncio
async def test_t19_07(case, tmp_path, settings):
    path = make_media(tmp_path, 'wav', settings)
    case[3].state.settings.media_root = tmp_path / 'missing'
    result = await case[0].post('/api/files', files={'files': ('a.wav', path.read_bytes())})
    assert result.status_code == 503 and 'ffprobe' in result.json()['message']
    assert not case[2].calls


def speech(folder):
    dest = folder / 'voice.wav'
    # 只用本机语音合成，固定测试词，不接触麦克风。
    script = '''Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;
    $s.SelectVoice('Microsoft Zira Desktop');$s.Rate=-2; $s.SetOutputToWaveFile($env:VOICE_FILE);
    $s.Speak('Welcome to the English language class. Today we learn about the computer.');$s.Dispose()'''
    import os
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                   check=True, env={**os.environ,'VOICE_FILE':str(dest)}, timeout=15)
    return dest


@pytest.mark.asyncio
async def test_t19_08(case, tmp_path, settings):
    from test_index import library, add
    from test_retrieve import ask, citations
    key = await library(case)
    voice = speech(tmp_path)
    silent = make_media(tmp_path,'mp4',settings)
    for path in [voice,silent]:
        result = await add(case, key, path.read_bytes(), path.name)
        assert result['status'] == 'ready'
        preview = await case[0].get('/api/files/' + result['file_id'] + '/preview', headers={'Range':'bytes=0-15'})
        assert preview.status_code == 206 and preview.content == path.read_bytes()[:16]
        assert preview.headers['content-type'].startswith('audio/' if path == voice else 'video/')
    parent = None
    for query, name, source in [('English','voice.wav','音轨'),('偏蓝','sample.mp4','画面')]:
        model, events = await ask(case, key, query, parent=parent)
        hit, = citations(events)
        assert hit['title'] == name and hit['locator'].startswith(source + ' 00:')
        print(query, hit['locator'])
        parent = events[-1]['data']['head_id']


@pytest.mark.asyncio
async def test_shutdown_does_not_publish_missing_result(case, monkeypatch):
    jobs = case[3].state.files
    original = jobs.parse
    def interrupted(path, name, work):
        result = original(path,name,work)
        work.cancel()
        return result
    monkeypatch.setattr(jobs, 'parse', interrupted)
    row = await finished(case, await upload(case), 'failed')
    assert '中断' in row['error']


def test_real_frame_and_delayed_audio(tmp_path, settings):
    from app.media.probe import probe
    from app.media.video import frames
    from app.media.work import Work
    from app.media.transcribe import transcribe
    path = tmp_path / 'delayed.mp4'
    subprocess.run([settings.media_root/'ffmpeg/ffmpeg.exe','-v','error','-nostdin',
        '-f','lavfi','-i','color=c=blue:s=160x96:r=1:d=7','-itsoffset','1.5','-i',speech(tmp_path),'-t','7',path], check=True)
    info = probe(path)
    hits = list(frames(path, info, Work(settings)))
    assert hits[1].locator == '画面 00:04.000'
    audio = transcribe(path, Work(settings), info)
    assert 1.4 <= info.audio_offset <= 1.6 and audio[0].locator.startswith('音轨 00:01.')


@pytest.mark.asyncio
async def test_frame_description_requires_upload_consent(case, tmp_path, settings):
    from app.files.attachments import read_segments
    from app.files.models import Upload
    from test_index import library
    from test_retrieve import ask, citations
    class Caption:
        calls = 0
        async def describe(self, images, question):
            self.calls += 1
            assert len(images) == 1 and images[0][1][:2] == b'\xff\xd8'
            return '["模拟蓝色海面"]'
    service = case[3].state.vision = Caption()
    case[3].state.settings.verified_vision_model = 'offline'
    content = make_media(tmp_path,'mp4',settings).read_bytes()
    await finished(case, await upload(case,'本地.mp4',content))
    assert service.calls == 0
    response = await case[0].post('/api/files?frame_model=offline', files={'files':('画面.mp4',content)})
    row = await finished(case,response.json()['items'][0])
    assert service.calls == 1
    key = await library(case)
    assert (await case[0].post(f'/api/knowledge-bases/{key}/documents',json={'file_id':row['id']})).is_success
    model, events = await ask(case, key, '蓝色海面')
    assert '模拟蓝色海面' in str(model.final) and citations(events)[0]['locator'] == '画面 00:00.000'
