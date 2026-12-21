import re
from io import BytesIO

from app.files.extract import Segment
from app.media.work import MediaError, Work


def recognize(data, number, work):
    timeout = getattr(work.settings, 'ocr_timeout', 30)
    name = f'第 {number} 页 OCR' if number else '图片 OCR'
    return work.python('ocr', str(number), data=data, timeout=timeout, label=name).decode('utf8').strip()


def read_page(data, number, work):
    text = recognize(data, number, work)
    if not text:
        raise MediaError(f'第 {number} 页 OCR 未识别出文字，请检查空白页或清晰度')
    return text


def ocr_pages(data: bytes, work=None) -> list[Segment]:
    from pypdf import PdfReader
    work = work or Work()
    pdf = PdfReader(BytesIO(data))
    if pdf.is_encrypted:
        raise MediaError('不支持加密 PDF')
    parts = []
    for i, page in enumerate(pdf.pages, 1):
        if work.cancelled.is_set():
            raise MediaError('处理已取消')
        text = page.extract_text().strip()
        # 仅有页码的文字层不能代替扫描正文；纯文本的短页则保留原文。
        footer = re.fullmatch(r'(?:第|page)?\s*[-–—]?\s*\d+(?:\s*(?:/|of)\s*\d+)?\s*(?:页|[-–—])?', text, re.I)
        if not any(c.isalnum() for c in text) or (footer and len(page.images)):
            text = read_page(data, i, work)
        parts.append(Segment(text, f'第 {i} 页'))
    return parts
