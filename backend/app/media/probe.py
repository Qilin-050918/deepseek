"""只允许本地普通文件和指定容器，不接受播放列表或网络协议。"""
import json
import math
from dataclasses import dataclass
from pathlib import Path
from sys import platform

from fastapi import HTTPException

from app.config import load_settings
from app.media.work import MediaError, Work


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    audio: bool
    video: bool
    formats: tuple[str, ...]
    audio_offset: float = 0
    video_duration: float = 0


def tool(work, name):
    if name not in ('ffmpeg', 'ffprobe'):
        raise MediaError('未知媒体工具')
    path = Path('/usr/bin') / name if platform == 'linux' else work.settings.media_root / name / (name + '.exe')
    if not path.is_file():
        raise MediaError(f'缺少本地 {name}，请安装到 MEDIA_ROOT/{name}/ 后重试')
    return path


def input_args(path: Path):
    if not path.is_file() or path.is_symlink():
        raise MediaError('媒体原件不可用')
    return ['-protocol_whitelist', 'file', '-format_whitelist', 'wav,mp3,mov', '-i', path.resolve()]


def check_duration(duration, settings):
    if not math.isfinite(duration) or duration <= 0:
        raise HTTPException(422, '无法确认媒体时长')
    if duration > settings.media_seconds:
        raise HTTPException(413, f'媒体时长超过 {settings.media_seconds} 秒')


def probe(path: Path, work=None) -> MediaInfo:
    work = work or Work(load_settings())
    result = work.run([tool(work, 'ffprobe'), '-v', 'error', '-of', 'json', '-show_entries',
        'format=duration,start_time,format_name:stream=codec_type,width,height,duration,start_time:stream_disposition=attached_pic',
        *input_args(path)], timeout=12, label='ffprobe 轨道检测')
    data = json.loads(result)
    streams = [s for s in data['streams'] if not s.get('disposition', {}).get('attached_pic')]
    if any(s.get('width', 0) * s.get('height', 0) > work.settings.max_pixels for s in streams):
        raise HTTPException(413, '视频画面像素超限')
    tracks = {s['codec_type'] for s in streams}
    fmt = data['format']
    duration = max(float(s.get('duration', 0)) for s in [fmt, *streams])
    check_duration(duration, work.settings)
    origin = float(fmt.get('start_time', 0))
    audio = next((s for s in streams if s['codec_type'] == 'audio'), {})
    video = next((s for s in streams if s['codec_type'] == 'video'), {})
    offset = float(audio.get('start_time', origin)) - origin
    length = float(video.get('duration', duration))
    return MediaInfo(duration, 'audio' in tracks, 'video' in tracks, tuple(fmt['format_name'].split(',')), offset, length)


def validate_media(path, ext, settings):
    work = Work(settings)
    try:
        tool(work, 'ffprobe')
        tool(work, 'ffmpeg')
    except MediaError as exc:
        raise HTTPException(503, str(exc)) from None
    info = probe(path, work)
    container = ext[1:] if ext in ('.mp3', '.wav') else 'mov'
    if container not in info.formats or info.video != (ext in ('.mp4', '.mov')) or not (info.audio or info.video):
        raise HTTPException(422, '容器或音视频轨道与扩展名不符')
