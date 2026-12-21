"""每段保留原件内的位置，不能把不支持的媒体或扫描页说成已读。"""
import csv
import json
import tomllib
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path

from app.files.archive import Expansion, members
from app.files.limits import OFFICE, TYPES


@dataclass(frozen=True)
class Segment:
    text: str
    locator: str


def cells(rows, sheet=''):
    for i, row in enumerate(rows, 1):
        for j, value in enumerate(row, 1):
            if value is not None and str(value).strip():
                yield Segment(str(value), f'{sheet}第 {i} 行第 {j} 列')


def office(data, ext):
    stream = BytesIO(data)
    if ext == '.docx':
        from docx import Document
        doc = Document(stream)
        for i, p in enumerate(doc.paragraphs, 1):
            yield Segment(p.text, f'第 {i} 段')
        for i, table in enumerate(doc.tables, 1):
            yield from cells(([c.text for c in r.cells] for r in table.rows), f'表 {i} ')
    elif ext == '.pptx':
        from pptx import Presentation
        for i, slide in enumerate(Presentation(stream).slides, 1):
            text = '\n'.join(s.text for s in slide.shapes if s.has_text_frame)
            yield Segment(text.strip(), f'第 {i} 张幻灯片')
    else:
        from openpyxl import load_workbook
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                if (sheet.max_row or 0) * (sheet.max_column or 0) > 2_000_000:
                    raise ValueError('工作表过大')
                yield from cells(sheet.iter_rows(values_only=True), sheet.title + ' ')
        finally:
            book.close()


def segments(data, name, budget):
    ext = Path(name).suffix.lower()
    if ext == '.zip':
        for path, raw in members(data, budget):
            for segment in segments(raw, path, budget):
                yield Segment(segment.text, f'{path} · {segment.locator}')
    elif ext in OFFICE:
        for _ in members(data, budget, office=True):
            pass  # 解析器读取之前逐项验证真实展开量
        yield from office(data, ext)
    elif ext == '.pdf':
        from pypdf import PdfReader
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted:
            raise ValueError('不支持加密 PDF')
        for i, page in enumerate(pdf.pages, 1):
            yield Segment(page.extract_text().strip(), f'第 {i} 页')
    elif TYPES.get(ext) in ('document', 'code'):
        text = data.decode('utf-8-sig')
        if '\0' in text:
            raise ValueError('不是文本文件')
        if ext == '.csv':
            yield from cells(csv.reader(StringIO(text)))
            return
        # 只验证结构，提供原始文本和行号，避免重序列化丢失来源。
        if ext == '.json':
            json.loads(text)
        elif ext == '.toml':
            tomllib.loads(text)
        elif ext == '.xml':
            from defusedxml.ElementTree import fromstring
            fromstring(text, forbid_dtd=True)
        elif ext in ('.yaml', '.yml'):
            import yaml
            try:
                yaml.safe_load(text)
            except yaml.YAMLError as exc:
                raise ValueError('YAML 无效') from exc
        for i, line in enumerate(StringIO(text), 1):
            yield Segment(line.rstrip('\r\n'), f'第 {i} 行')
    else:
        raise ValueError('文件类型不支持文本提取')


def extract(data: bytes, name: str, budget=None) -> list[Segment]:
    result = []
    total = 0
    for part in segments(data, name, budget or Expansion()):
        if part.text.strip():
            total += len(part.text)
            if len(result) >= 250_000 or total > 50_000_000:
                raise ValueError('解析结果超限')
            result.append(part)
    if not result:
        raise ValueError('没有可提取的文本')
    return result
