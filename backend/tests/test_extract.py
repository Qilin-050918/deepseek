import io
from datetime import timedelta
from zipfile import ZipFile, ZipInfo

import pytest
from app.chat.trash import utcnow
from test_runs import case, body
from test_branches import send
from test_uploads import upload, finished
from test_context import temporary


def parse(data, name):
    from app.files.extract import extract
    return extract(data, name)


def lecture():
    from fpdf import FPDF
    doc = FPDF()
    for text in ['Intro', 'Graph routing: ORANGE-72']:
        doc.add_page()
        doc.set_font('Helvetica', size=12)
        doc.text(20, 20, text)
    return bytes(doc.output())


def test_t15_01():
    hit, = [s for s in parse(lecture(), 'a.pdf') if 'ORANGE' in s.text]
    assert hit.locator == '第 2 页'


@pytest.mark.parametrize('ext, expected', [('docx', '第 2 段'), ('pptx', '第 2 张幻灯片')])
def test_t15_02(ext, expected):
    from docx import Document
    from pptx import Presentation
    stream = io.BytesIO()
    if ext == 'docx':
        doc = Document()
        doc.add_paragraph('前言')
        doc.add_paragraph('样例')
    else:
        doc = Presentation()
        for title in ('前言', '样例'):
            doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = title
    doc.save(stream)
    assert [(s.text, s.locator) for s in parse(stream.getvalue(), 'a.' + ext)][-1] == ('样例', expected)


def test_t15_03():
    import openpyxl
    stream = io.BytesIO()
    book = openpyxl.Workbook()
    book.active.append(['=1+1', '样例'])
    book.save(stream)
    cell, = parse(stream.getvalue(), 'a.xlsx')
    assert cell.text == '样例' and cell.locator == 'Sheet 第 1 行第 2 列'
    cell, = parse(',样例'.encode(), 'a.csv')
    assert (cell.text, cell.locator) == ('样例', '第 1 行第 2 列')


@pytest.mark.parametrize('ext', ['txt', 'md', 'py', 'log', 'js'])
def test_t15_04(ext):
    result = parse(b'one\n\nraise RuntimeError()', 'a.' + ext)
    assert result[-1].text == 'raise RuntimeError()' and result[-1].locator == '第 3 行'


@pytest.mark.parametrize('name,text', [('a.json', '{"a":"样例"}'), ('a.xml','<a>样例</a>'),
                                      ('a.yaml','a: 样例'), ('a.toml', 'a="样例"')])
def test_t15_05(name, text):
    assert '样例' in parse(text.encode(), name)[0].text
    with pytest.raises(ValueError):
        parse(b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///not-readable">]><a>&x;</a>', 'a.xml')
    with pytest.raises(ValueError):
        parse(b'!!python/object:builtins.object {}', 'a.yaml')


def archive(*paths):
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as z:
        for path in paths:
            z.writestr(path, b'line')
    return stream.getvalue()


def test_t15_06():
    parts = parse(archive('甲/a.txt', '乙/a.txt'), 'a.zip')
    assert [s.locator for s in parts] == ['甲/a.txt · 第 1 行', '乙/a.txt · 第 1 行']


@pytest.mark.parametrize('name', ['../a.txt', '/a.txt', 'C:\\a.txt', 'nested.zip', 'link.txt', 'encrypted.txt'])
def test_t15_07(name):
    info = ZipInfo(name)
    if name == 'link.txt':
        info.external_attr = 0o120777 << 16
    data = archive(info)
    if name == 'encrypted.txt':
        data = bytearray(data)
        data[data.index(b'PK\x01\x02') + 8] |= 1
        data[6] |= 1
        with ZipFile(io.BytesIO(data)) as zipped:
            assert zipped.infolist()[0].flag_bits & 1
    with pytest.raises(ValueError):
        parse(data, 'a.zip')


def test_t15_08():
    from app.files.archive import Expansion
    limits = Expansion()
    limits.consume(100, 200_000_000)
    with pytest.raises(ValueError):
        Expansion().consume(101, 1)
    with pytest.raises(ValueError):
        Expansion().consume(1, 200_000_001)


@pytest.mark.asyncio
async def test_t15_09(case):
    item = await finished(case, await upload(case, data=b'FULL-42'))
    head = await send(case, '读附件', attachment_ids=[item['id']])
    assert 'FULL-42' in repr(case[2].calls[-1])
    other = await finished(case, await upload(case, data=b'X' * 150000 + b' BLUE NEEDLE'))
    await send(case, 'NEEDLE', head, attachment_ids=[other['id']])
    messages = repr(case[2].calls[-1])
    assert '节选' in messages and 'BLUE NEEDLE' in messages and len(messages) < 30000


@pytest.mark.asyncio
async def test_t15_10(case):
    client = case[0]
    item = await finished(case, await upload(case, data=b'PRIVATE-42'))
    await send(case, '问', attachment_ids=[item['id']])
    other = (await client.post('/api/conversations', json={})).json()['id']
    url = f'/api/conversations/{other}/runs'
    assert (await client.post(url, json=body(attachment_ids=[item['id']]))).status_code == 404
    await send((client, url), '问')
    assert 'PRIVATE-42' not in repr(case[2].calls[-1])
    temp = await temporary(case)
    item = await finished(case, await upload(case, data=b'TEMP-ONLY', chat=temp))
    await send((client, f'/api/conversations/{temp}/runs'), '临时', attachment_ids=[item['id']])
    assert 'TEMP-ONLY' in repr(case[2].calls[-1])


@pytest.mark.asyncio
async def test_edit_fork_keeps_draft_attachment(case):
    client, base = case[0], case[1][:-5]
    item = await finished(case, await upload(case, data=b'EDIT-DRAFT'))
    await send(case, '旧问题', attachment_ids=[item['id']])
    question = (await client.get(base + '/history')).json()['turns'][0]['question_id']
    branch = (await client.post(base + '/fork', json={'at_id':question, 'edit':True})).json()
    assert (await client.post(base + '/trash')).is_success
    assert (await client.post('/api/conversations/empty', json={'confirmed':True})).is_success
    draft, = branch['draft_files']
    assert draft['name'] == item['name']
    await send((client, f"/api/conversations/{branch['id']}/runs"), '新问题', attachment_ids=[draft['id']])
    assert 'EDIT-DRAFT' in repr(case[2].calls[-1])


@pytest.mark.asyncio
async def test_zip_preview_is_readable(case):
    item = await finished(case, await upload(case, 'sample.zip', archive('甲/a.txt')))
    base = '/api/files/' + item['id']
    preview = await case[0].get(base + '/preview')
    assert '甲/a.txt · 第 1 行' in preview.text and 'line' in preview.text
    assert (await case[0].get(base + '/download')).content.startswith(b'PK')


@pytest.mark.asyncio
async def test_t15_11(case):
    client, base = case[0], case[1][:-5]
    item = await finished(case, await upload(case, data=b'SHARED'))
    head = await send(case, '读', attachment_ids=[item['id']])
    assert await case[3].state.files.expire(utcnow() + timedelta(days=2)) == []
    copy = (await client.post(base + '/fork', json={'at_id':head})).json()
    url = '/api/files/' + item['id'] + '/download'
    for path in [base, '/api/conversations/' + copy['id']]:
        assert (await client.post(path + '/trash')).is_success
        assert (await client.post('/api/conversations/empty', json={'confirmed':True})).is_success
        if path == base:
            assert (await client.get(url)).content == b'SHARED'
            await send((client, '/api/conversations/' + copy['id'] + '/runs'), '继续', copy['head_id'])
            assert 'SHARED' in repr(case[2].calls[-1])
    assert (await client.get(url)).status_code == 404
    assert not list(case[3].state.files.store.root.glob('*'))
