"""绘图没有隐式工具入口：只有用户提交的一次性运行可以进入生成路径。"""
import asyncio
import re
from io import BytesIO
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from PIL import Image

from app.chat.trash import utcnow
from app.media.models import Artwork
from app.media.work import MediaError, cancellable
from app.runs.models import Run, new_id


def drawing_request(text):
    return bool(re.match(r'^(?:请|能否|可以|麻烦|帮我|给我|为我|你|\s)*(?:画一[张幅个]|画个|画幅|绘制|生成一[幅张].{0,50}(?:图|画)|文生图|生图)', text))


def validate_request(body, painter):
    if body.output != 'image':
        if body.image_confirmed or body.image_size is not None:
            raise HTTPException(422, '文字请求不能包含绘图授权')
        return
    if (not body.image_confirmed or body.attachment_ids or body.kb_id or body.vision_confirmed
            or body.regenerate_id or len(body.text) > 2000):
        raise HTTPException(422, '请用独立提示词确认生成一张图片，不能包含附件或其他操作')
    if not painter:
        raise HTTPException(409, '未配置已核验的绘图服务')
    if body.models != [painter.name] or (body.image_size is not None and body.image_size not in painter.sizes):
        raise HTTPException(422, '绘图模型或尺寸未核验，请重新确认')


class Painter:
    simulated = False

    def __init__(self, settings):
        self.settings = settings
        self.name = settings.verified_image_model
        self.sizes = settings.verified_image_sizes

    async def draw(self, prompt, size):
        payload = {'model': self.name, 'prompt': prompt}
        if size:
            payload['image_size'] = size
        secret = self.settings.siliconflow_api_key.get_secret_value()
        async with httpx.AsyncClient(trust_env=False, timeout=self.settings.image_timeout) as client:
            result = await client.post('https://api.siliconflow.cn/v1/images/generations',
                json=payload, headers={'Authorization': 'Bearer ' + secret})
            result.raise_for_status()
            item, = result.json()['images']
            url = item['url']
            link = urlsplit(url)
            if (link.scheme != 'https' or link.username is not None or link.port not in (None,443)
                    or link.hostname not in self.settings.image_download_hosts or '\\' in url):
                raise MediaError('作品下载域名未经核验；请求可能已计费，请勿重复提交')
            # 不携带鉴权头下载作品，不接受重定向或超限响应。
            async with client.stream('GET', url, follow_redirects=False) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > self.settings.file_mb['image'] * 1_000_000:
                        raise MediaError('作品超过图片大小限制，请勿重复提交')
                    data.extend(chunk)
                return bytes(data)


def check_artwork(data, settings):
    if not data or len(data) > settings.file_mb['image'] * 1_000_000:
        raise MediaError('返回的图片大小无效')
    with Image.open(BytesIO(data), formats=['PNG','JPEG','WEBP']) as image:
        if image.width * image.height > settings.max_pixels or getattr(image, 'is_animated', False):
            raise MediaError('作品必须是符合像素限制的静态图片')
        image.load()
        return {'PNG':'image/png','JPEG':'image/jpeg','WEBP':'image/webp'}[image.format]


async def generate_image(state, scope, run, stop, temporary):
    body, painter = run.body, state.painter
    if not body.get('image_confirmed') or not painter or body['models'] != [painter.name]:
        raise MediaError('绘图未获授权')
    if not temporary:
        async with state.sessions() as db:
            active = await db.get(Run, run.id)
            if not active or active.status != 'running' or active.user_id != scope.user_id:
                stop.set()
    if stop.is_set():
        return None
    try:
        async with asyncio.timeout(state.settings.image_timeout):
            data = await cancellable(painter.draw(body['text'], body['image_size']), stop)
            if stop.is_set():
                return None
        mime = await asyncio.to_thread(check_artwork, data, state.settings)
    except (TimeoutError, httpx.TimeoutException):
        raise MediaError('绘图请求超时，可能已计费，不会自动重试') from None
    except MediaError:
        raise
    except Exception:
        raise MediaError('未取得有效作品，请核对服务状态和费用，不会自动重试') from None
    if stop.is_set():
        return None
    files = state.files
    row = Artwork(id=new_id(), user_id=scope.user_id, run_id=run.id, key=files.store.key(),
                  backend='temporary' if temporary else state.settings.write_backend, mime=mime, created_at=utcnow(),
                  model=painter.name, simulated=painter.simulated)

    async def blocks():
        yield data

    store = files.storage(row)
    await store.put(row.key, blocks())
    published = False
    try:
        if temporary:
            if (stop.is_set() or state.temporary.get(scope, run.chat_id) is not temporary
                    or run.status != 'running'):
                return None
            files.artworks[row.id] = (run.chat_id, row)
        else:
            async with state.sessions.begin() as db:
                active = await db.get(Run, run.id, with_for_update=True)
                if not active or active.status != 'running' or active.user_id != scope.user_id or stop.is_set():
                    return None
                db.add(row)
        published = True
        return {'image_id': row.id, 'simulated': row.simulated, 'model': row.model}
    finally:
        if not published:
            await files.discard(store, row.key)
