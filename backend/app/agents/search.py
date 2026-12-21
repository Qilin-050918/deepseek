"""Tavily 网络边界：只接受经过本地筛选的公开关键词。"""
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

if TYPE_CHECKING:
    from app.agents.state import TaskContext


class SearchFailure(Exception):
    """只携带本地生成的公开提示，不携带请求、密钥或上游错误。"""


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    content: str


# 不信任模型自己声明的“公开性”。首版使用公开词表，未知词宁可不发。
PUBLIC_TERMS = (
    '天气 气温 降雨 空气质量 预报 台风 新闻 赛事 比赛 赛程 票价 交通 地铁 政策 公告 '
    '发布 版本 更新 价格 汇率 利率 走势 节假日 放假 时间 文档 教程 最新 今天 明天 本周 今年 '
    '中国 北京 上海 广州 深圳 杭州 成都 南京 重庆 武汉 西安 天津 苏州 香港 日本 美国 欧洲 '
    '人工智能 大模型 硅基流动 搜索 引擎 科技 经济 财经 体育 教育 高考 奥运会 世界杯 '
    'Python Java TypeScript JavaScript Vue React FastAPI MySQL LangChain LangGraph DeepSeek '
    'Qwen Tavily OpenAI Windows Linux Git Docker Chrome AI'
).split()


def public_query(query: str, question: str) -> str:
    # 禁止外发的说明可能在敏感词之后，不能只截取标记之前的文本。
    compact = re.sub(r'[\s\u200b-\u200f\ufeff]+', '', question).casefold()
    if re.search(r'口令|密码|密钥|保密|机密|秘密|隐私|私密|私有|内部|敏感|凭据|账号|验证码|'
                 r'(?:不|勿|别|禁止|严禁|不得).{0,8}(?:外发|外传|发送|上传|共享|公开|联网|搜索|检索|上网|泄露)|'
                 r'password|token|secret|private|confidential|apikey|do(?:not|n.t)(?:share|send|search)', compact):
        return ''
    # 附件及其后面的文字全部排除；历史与工具结果根本不参与筛选。
    public = re.split(r'附件|客户|电话|邮箱|身份证|attachment', question, maxsplit=1, flags=re.I)[0].casefold()
    proposed = query.casefold()
    matches = []
    for term in PUBLIC_TERMS:
        word = term.casefold()
        pattern = re.escape(word) if not word.isascii() else rf'(?<![a-z0-9_-]){word}(?![a-z0-9_-])'
        if (match := re.search(pattern, public)) and re.search(pattern, proposed):
            matches.append((match.start(), term))
    # 使用原问题中的顺序及固定拼写，模型不能借大小写、重复或排序夹带数据。
    return ' '.join(term for _, term in sorted(matches)[:8])


def safe_url(value: str) -> bool:
    if len(value) > 2048 or re.search(r'[\s\\\x00-\x1f\x7f]', value):
        return False
    try:
        url = urlsplit(value)
        if url.scheme != 'https' or url.port not in (None, 443) or url.username is not None:
            return False
        host = url.hostname or ''
    except ValueError:
        return False
    return bool(re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host)
                and not host.endswith(('.local', '.localhost', '.internal')))


class Citations:
    """跨分片识别网页与资料编号；文件 ID 和定位符只取自真实命中。"""
    def __init__(self, sources: list[Source], documents=None):
        self.sources = sources
        self.documents = documents if documents is not None else []
        self.pending = ''
        self.seen = set()

    def feed(self, text: str, *, final: bool = False) -> tuple[str, list[dict]]:
        text = self.pending + text
        self.pending = ''
        links = []
        if not final:
            pos = text.rfind('[')
            if pos >= 0 and re.fullmatch(r'\[(?:网(?:页\s*\d*)?|资(?:料\s*\d*)?)?', text[pos:]):
                text, self.pending = text[:pos], text[pos:]

        def resolve(match):
            kind, digits = match.groups()
            records = self.sources if kind == '网页' else self.documents
            index = int(digits) if len(digits) < 7 else 0
            if not 1 <= index <= len(records):
                return ''
            if (kind, index) not in self.seen:
                source = records[index - 1]
                link = {'id': index, 'title': source.title}
                if kind == '网页':
                    link['url'] = source.url
                else:
                    link.update(file_id=source.file_id, locator=source.locator)
                links.append(link)
                self.seen.add((kind, index))
            return f'[{kind} {index}]'

        return re.sub(r'\[(网页|资料)\s*(\d+)\]', resolve, text), links


class Tavily:
    def __init__(self, key: SecretStr):
        self.key = key

    async def __call__(self, query: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
            response = await client.post('https://api.tavily.com/search',
                headers={'Authorization': 'Bearer ' + self.key.get_secret_value()},
                json={'query': query, 'max_results': 5})
            response.raise_for_status()
            return response.json()['results']


async def search_public(query: str, ctx: 'TaskContext') -> list[Source]:
    keywords = public_query(query, ctx.run.body['text'])
    if not keywords:
        raise SearchFailure('未发送搜索请求，请补充可识别的公开关键词。')
    if ctx.search is None:
        raise SearchFailure('未配置搜索服务，信息未核实。')
    try:
        rows = await ctx.search(keywords)
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
        raise SearchFailure('搜索服务暂不可用，信息未核实。') from None
    sources = []
    for row in rows[:5] if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        title, url, content = row.get('title'), row.get('url'), row.get('content', '')
        if (isinstance(title, str) and title.strip() and isinstance(url, str) and safe_url(url)
                and isinstance(content, str)):
            sources.append(Source(title.strip()[:200], url, content[:1500]))
    if not sources:
        raise SearchFailure('没有找到可靠来源，信息未核实。')
    return sources
