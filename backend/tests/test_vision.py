from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from fpdf import FPDF

from test_branches import send
from test_runs import body, case, login
from test_uploads import upload, finished


def picture(color='white', fmt='PNG', size=(128, 96), text=None):
    image = Image.new('RGB', size, color)
    if text:
        font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 80)
        ImageDraw.Draw(image).text((32, 12), text, fill='black', font=font)
    output = BytesIO()
    image.save(output, fmt)
    return output.getvalue()


def scan(text=None):
    doc = FPDF()
    doc.add_page()
    doc.set_font('Helvetica', size=14)
    doc.text(20, 20, 'First page')
    doc.add_page()
    doc.image(BytesIO(picture(size=(540,150), text=text)), x=15, y=30, w=170)
    return bytes(doc.output())


@pytest.mark.parametrize('fmt', ['PNG','JPEG','WEBP'])
def test_t18_01(fmt):
    from app.media.vision import decode
    assert decode(picture(fmt=fmt)).size == (128,96)


@pytest.mark.asyncio
async def test_oversized_before_vision(case):
    data = picture(size=(5001, 5000))
    response = await case[0].post('/api/files', files={'files': ('large.png', data)})
    assert response.status_code == 413 and not case[2].calls


class Vision:
    def __init__(self):
        self.calls = []

    async def describe(self, images, question):
        self.calls.append([key for key, _ in images])
        return '视觉结果：先蓝后红'


@pytest.mark.asyncio
async def test_t18_02(case, credentials):
    vision = case[3].state.vision = Vision()
    item = await finished(case, await upload(case, 'a.png', picture('blue')))
    await login(case[0], {**credentials, 'username': '乙' + credentials['username']})
    chat = (await case[0].post('/api/conversations', json={})).json()['id']
    response = await case[0].post(f'/api/conversations/{chat}/runs',
        json=body(attachment_ids=[item['id']], vision_confirmed=True))
    assert response.status_code == 404 and not vision.calls


@pytest.mark.asyncio
async def test_t18_03(case):
    vision = case[3].state.vision = Vision()
    keys = []
    for color in ['green','blue','red']:
        item = await finished(case, await upload(case, color+'.png', picture(color)))
        keys.append(item['id'])
    head = await send(case, '图片信息', attachment_ids=keys[:1])
    assert not vision.calls
    await send(case, '比较这两张', head, attachment_ids=keys[1:], vision_confirmed=True)
    assert vision.calls == [keys[1:]]
    assert '先蓝后红' in repr(case[2].calls[-1]) and 'green.png' not in repr(case[2].calls[-1])


def test_t18_04(monkeypatch):
    from app.media import ocr
    called = []
    def read(data, number, work):
        called.append(number)
        return '第二页'
    monkeypatch.setattr(ocr, 'read_page', read)
    parts = ocr.ocr_pages(scan())
    assert called == [2] and [(x.text, x.locator) for x in parts] == [('First page','第 1 页'), ('第二页','第 2 页')]


@pytest.mark.asyncio
async def test_t18_05(case):
    item = await finished(case, await upload(case,'空白.pdf',scan()), 'failed')
    assert '第 2 页' in item['error'] and 'OCR' in item['error']
    case[3].state.settings.ocr_timeout = 0.001
    item = await finished(case, await upload(case, '超时.pdf', scan('学习讲义')), 'failed')
    assert '超时' in item['error']


@pytest.mark.asyncio
async def test_t18_06(case):
    from test_index import library, add
    from test_retrieve import ask, citations
    key = await library(case)
    await add(case, key, scan('学习讲义'), '扫描件.pdf')
    model, events = await ask(case, key, '学习讲义')
    assert '学习讲义' in model.final[-1]['content'] and citations(events)[0]['locator'] == '第 2 页'


def test_scan_with_page_number():
    from app.media.ocr import ocr_pages
    doc = FPDF()
    doc.add_page()
    doc.image(BytesIO(picture(size=(540,150), text='学习讲义')), x=15, y=30, w=170)
    doc.set_font('Helvetica', size=12)
    doc.text(100, 275, '1')
    result, = ocr_pages(bytes(doc.output()))
    assert result.locator == '第 1 页' and '学习讲义' in result.text
