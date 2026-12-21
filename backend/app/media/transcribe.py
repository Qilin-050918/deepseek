import json
import math
from pathlib import Path

from app.config import load_settings
from app.files.extract import Segment
from app.media.probe import input_args, probe, tool
from app.media.work import MediaError, Work


def stamp(seconds):
    minutes, rest = divmod(int(seconds * 1000), 60000)
    return f'{minutes:02d}:{rest // 1000:02d}.{rest % 1000:03d}'


def timeline(rows, duration):
    result = []
    for start, end, text in sorted(rows):
        if not math.isfinite(start) or not math.isfinite(end):
            continue
        start, end = max(0, start), min(duration, end)
        if start < end and text.strip():
            result.append(Segment(text.strip(), f'音轨 {stamp(start)}–{stamp(end)}'))
    return result


def transcribe(path: Path, work=None, info=None) -> list[Segment]:
    work = work or Work(load_settings())
    info = info or probe(path, work)
    if not info.audio:
        return []
    model = work.settings.media_root / 'whisper-tiny'
    if not all((model / name).is_file() for name in ['model.bin','config.json','tokenizer.json','vocabulary.txt']):
        raise MediaError('缺少本地转写模型，请检查 MEDIA_ROOT/whisper-tiny 后重试')
    # 不将原始容器交给模型，只允许经过限制的单声道 PCM 经管道进入离线进程。
    pcm = work.run([tool(work, 'ffmpeg'), '-nostdin', '-v', 'error', *input_args(path),
        '-map', '0:a:0', '-t', str(info.duration), '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'],
        timeout=90, label='音频解码')
    result = work.python('speech', str(model.resolve()), data=pcm,
                         timeout=work.settings.asr_timeout, label='本地语音转写')
    rows = [(start + info.audio_offset, end + info.audio_offset, text) for start, end, text in json.loads(result)]
    return timeline(rows, info.duration)
