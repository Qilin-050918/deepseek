"""文字计划只可建议提示词；已确认的独立图片请求才由入口注入一次绘图能力。"""
from .base import Work, graph


def build(work: Work | None = None, *, draw=None):
    async def prepare(state):
        if draw is not None:
            return {'image': await draw()}
        if work is None:
            return {'text': '尚未生成图片，请先检查提示词并确认绘图。'}
        suggestion = await work.generate('改写为清晰的绘图提示词，不能生成图片或声称已生成。', '')
        return {'text': '仅为绘图建议，尚未生成图片：' + suggestion}
    return graph(prepare=prepare)
