"""ZIP 和 Office 共享展开预算；仅读取字节，绝不按成员路径落盘。"""
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from stat import S_ISLNK
from zipfile import BadZipFile, ZipFile

from app.files.limits import TYPES


@dataclass
class Expansion:
    count: int = 100
    size: int = 200_000_000

    def consume(self, count, size):
        self.count -= count
        self.size -= size
        if min(self.count, self.size) < 0:
            raise ValueError('压缩包展开超限')


def members(data, budget, *, office=False):
    seen = set()
    try:
        with ZipFile(BytesIO(data)) as archive:
            budget.consume(len(archive.infolist()), 0)
            for info in archive.infolist():
                name = info.orig_filename.replace('\\', '/')
                path = PurePosixPath(name)
                if (path.is_absolute() or '..' in path.parts or ':' in name or '\0' in name
                        or S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1
                        or str(path) in seen or info.file_size > budget.size):
                    raise ValueError('压缩成员无效或超限')
                seen.add(str(path))
                if info.is_dir():
                    continue
                ext = path.suffix.lower()
                if ext == '.zip' or (not office and TYPES.get(ext) not in ('code', 'document')):
                    raise ValueError('不支持嵌套包或该成员类型')
                with archive.open(info) as stream:
                    raw = stream.read(budget.size + 1)
                budget.consume(0, len(raw))
                if raw.startswith(b'PK\x03\x04') and (office or ext not in ('.docx', '.xlsx', '.pptx')):
                    raise ValueError('禁止嵌套压缩包')
                if office and (ext in ('.xml', '.rels') and b'<!DOCTYPE' in raw.replace(b'\x00', b'').upper()
                               or name.lower().endswith('vbaproject.bin')):
                    raise ValueError('Office 文件包含不支持的活动内容')
                yield str(path), raw
    except (BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise ValueError('无法读取压缩文件') from exc
