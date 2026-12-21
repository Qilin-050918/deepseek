"""先按实际字节限流，再核对内容。不使用请求声明的长度和 MIME。"""
import codecs
from pathlib import Path
from zipfile import ZipFile

from fastapi import HTTPException
from mutagen import File as Media
from PIL import Image

EXTENSIONS = {
    'image': 'png jpg jpeg webp', 'zip': 'zip', 'audio': 'mp3 wav m4a', 'video': 'mp4 mov',
    'document': 'pdf docx pptx xlsx csv txt md markdown json xml yaml yml toml log',
    'code': 'py js ts tsx jsx vue java c cpp cc h hpp cs go rs php rb sql html css scss sh ps1 kt swift lua r',
}
TYPES = {'.' + ext: kind for kind, group in EXTENSIONS.items() for ext in group.split()}
OFFICE = {'.docx': 'word/document.xml', '.xlsx': 'xl/workbook.xml', '.pptx': 'ppt/presentation.xml'}


def kind(name):
    result = TYPES.get(Path(name).suffix.lower())
    if not result or len(name) > 240 or any(c in '/\\:' or ord(c) < 32 for c in name):
        raise HTTPException(422, '文件名或格式不支持')
    return result


class Batch:
    def __init__(self, settings):
        self.settings = settings
        self.total = self.current = 0

    def add(self, name, size):
        self.current += size
        self.total += size
        if self.current > self.settings.file_mb[kind(name)] * 1_000_000:
            raise HTTPException(413, f'{name} 超过单文件大小限制')
        if self.total > self.settings.batch_bytes:
            raise HTTPException(413, '本批文件总大小超限')

    async def chunks(self, file):
        self.current = 0
        while block := await file.read(256 * 1024):
            self.add(file.filename, len(block))
            yield block
        if not self.current:
            raise HTTPException(422, f'{file.filename} 为空')


def validate(path, name, settings):
    ext = Path(name).suffix.lower()
    group = kind(name)
    try:
        if group == 'image':
            with Image.open(path, formats=['PNG', 'JPEG', 'WEBP']) as image:
                if image.format != {'.jpg': 'JPEG'}.get(ext, ext[1:].upper()):
                    raise ValueError
                if image.width * image.height > settings.max_pixels:
                    raise HTTPException(413, f'{name} 图片像素超限')
                image.verify()
        elif group in ('audio', 'video'):
            media = Media(path)
            formats = {'.mp3': 'MP3', '.wav': 'WAVE', '.m4a': 'MP4', '.mp4': 'MP4', '.mov': 'MP4'}
            if type(media).__name__ != formats[ext] or media.info.length <= 0:
                raise ValueError
            if media.info.length > settings.media_seconds:
                raise HTTPException(413, f'{name} 时长超限')
        elif ext in OFFICE or ext == '.zip':
            with ZipFile(path) as archive:
                if ext in OFFICE and OFFICE[ext] not in archive.namelist():
                    raise ValueError
        elif ext == '.pdf':
            with path.open('rb') as stream:
                if stream.read(5) != b'%PDF-':
                    raise ValueError
        else:
            with path.open('rb') as stream:
                decoder = codecs.getincrementaldecoder('utf-8-sig')()
                if stream.peek(5).startswith((b'%PDF-', b'PK\x03\x04')):
                    raise ValueError
                while block := stream.read(256 * 1024):
                    if '\0' in decoder.decode(block):
                        raise ValueError
                decoder.decode(b'', final=True)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, f'{name} 格式与内容不符或文件损坏，文本请使用 UTF-8') from None
