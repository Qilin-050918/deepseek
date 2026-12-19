"""唯一的模型网络边界。只向硅基流动发送已获确认的对话。"""

from collections.abc import AsyncIterator

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.providers.catalog import Catalog
from app.providers.types import Message, ModelChunk, ModelRoute


class SiliconFlow:
    def __init__(self, key: SecretStr | None, catalog: Catalog):
        self.key = key
        self.catalog = catalog

    async def generate(self, route: ModelRoute, messages: list[Message], *,
                       confirmed: bool = False) -> AsyncIterator[ModelChunk]:
        if not confirmed or not self.key or not self.key.get_secret_value().strip():
            raise PermissionError('需要配置密钥并确认外部模型调用')
        # 不信任调用方传来的供应商 ID 和原生参数，重新按能力表生成。
        approved = self.catalog.resolve(route.alias, route.effort, False)
        if approved.answer != route.answer or approved.params != route.params:
            raise ValueError('模型配置已发生变化，请重新选择')
        model = ChatOpenAI(
            model=approved.answer, api_key=self.key, base_url='https://api.siliconflow.cn/v1',
            extra_body=approved.params, stream_usage=True, max_retries=0, timeout=60,
        )
        async for part in model.astream(messages):
            # 只提取回答文本和总用量，不传递推理、工具载荷或 SDK 元数据。
            text = part.text
            usage = None
            if part.usage_metadata:
                usage = {key: part.usage_metadata[key] for key in ('input_tokens', 'output_tokens', 'total_tokens')}
            if text or usage:
                yield ModelChunk(text=text, usage=usage)
