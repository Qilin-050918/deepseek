"""只接受已选父链的角色和可见正文，不序列化原始运行、工具参数或文件路径。"""
import asyncio
import json
from pathlib import Path

from fastapi import HTTPException
from fpdf import FPDF

from app.chat.history import path
from app.chat.service import owned_chat


def pdf_bytes(text, font: Path):
    if not font.is_file():
        raise HTTPException(503, '请在后端配置可嵌入的中文字体 PDF_FONT')
    pdf = FPDF()
    pdf.add_page()
    pdf.add_font('Chinese', fname=str(font))
    pdf.set_font('Chinese', size=11)
    pdf.multi_cell(0, 7, text, wrapmode='CHAR')
    return bytes(pdf.output())


async def export_path(db, scope, chat_id, kind, font) -> bytes:
    chat = await owned_chat(db, scope, chat_id)
    messages = await path(db, scope, chat_id, chat.head_id)
    await db.commit()
    rows = [{'role': m['role'], 'content': m['content']} for m in messages if m['role'] in ('user', 'assistant')]
    if kind == 'json':
        return json.dumps(rows, ensure_ascii=False, indent=2).encode()
    prefix = '## ' if kind == 'md' else ''
    names = {'user': '我', 'assistant': '知舟'}
    text = '\n\n'.join(f"{prefix}{names[m['role']]}\n\n{m['content']}" for m in rows)
    if kind == 'md':
        return text.encode()
    return await asyncio.to_thread(pdf_bytes, text, font)
