import tomllib
from pathlib import Path

from app.providers.types import ModelInfo, ModelRoute, ModelSpec


def automatic_effort(model: ModelSpec, text: str) -> str:
    """本地启发式规则：只选已配置档位，不额外发一次模型请求。"""
    if model.thinking == 'none':
        return 'auto'
    question = text.strip().casefold().rstrip('!！?？。.')
    if question in {'你好', '您好', '嗨', '谢谢', '早上好', 'hello', 'hi', 'thanks'}:
        return 'off'
    if any(word in question for word in ('推导', '证明', '分步', '多步', '逐步', 'step by step', 'prove')):
        target = 'high'
    elif len(question) > 160 or any(word in question for word in ('比较', '对比', '分析', '解释', 'compare')):
        target = 'medium'
    else:
        target = 'low'
    if model.thinking == 'binary':
        return 'off' if target == 'low' else 'on'
    levels = ('off', 'low', 'medium', 'high')
    return next(level for level in reversed(levels[:levels.index(target) + 1]) if level in model.efforts)


class Catalog:
    def __init__(self, models: list[ModelSpec], *, configured: bool):
        self.models = {model.alias: model for model in models}
        if len(self.models) != len(models):
            raise ValueError('模型别名重复')
        self.configured = configured

    @classmethod
    def load(cls, path: Path, *, configured: bool) -> 'Catalog':
        with path.open('rb') as file:
            items = tomllib.load(file)['models']
        return cls([ModelSpec.model_validate(item) for item in items], configured=configured)

    def unavailable_reason(self, model: ModelSpec) -> str | None:
        if not self.configured:
            return '后端未配置硅基流动密钥'
        if not model.verified:
            return '尚未核验模型能力与费用'
        return None

    def resolve(self, alias: str, effort: str, needs_tools: bool, *, text: str = '') -> ModelRoute:
        model = self.models.get(alias)
        if model is None:
            raise ValueError('未知模型别名')
        if reason := self.unavailable_reason(model):
            raise ValueError(reason)
        if effort == 'auto':
            effort = automatic_effort(model, text)
        if needs_tools and not model.tools:
            raise ValueError('当前模型不支持工具调用')
        return ModelRoute(alias=alias, router=model.model_id, answer=model.model_id,
                          effort=effort, params=model.native_params(effort))

    def public_models(self) -> list[ModelInfo]:
        result = []
        for model in self.models.values():
            reason = self.unavailable_reason(model)
            result.append(ModelInfo(alias=model.alias, label=model.label, enabled=reason is None,
                                    reason=reason, tools=model.tools, efforts=model.efforts))
        return result
