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
        params = model.native_params(effort)
        router, router_params = model, params
        conflict = params.get('enable_thinking') and not model.tools_with_thinking
        if needs_tools and (not model.tools or conflict):
            # 按配置顺序选已核验的工具模型，不能把回答模型的预算传给它。
            fallback = next((m for m in self.models.values() if m.tools and m.model_id != model.model_id
                             and self.unavailable_reason(m) is None), None)
            if fallback is None:
                raise ValueError('没有兼容的工具决策模型')
            router = fallback
            router_params = router.native_params('off' if 'off' in router.efforts else 'auto')
        return ModelRoute(alias=alias, router_alias=router.alias, router=router.model_id,
                          router_params=router_params, answer=model.model_id, effort=effort, params=params,
                          use_tools=needs_tools)

    def for_chat(self, alias: str, effort: str, *, text: str = '', needs_tools: bool = False) -> ModelRoute:
        # 无兼容工具模型时保留普通聊天；显式要求工具的预检仍严格报错。
        direct = self.resolve(alias, effort, False, text=text)
        compatible = any(m.tools and not self.unavailable_reason(m) and (
            m.model_id != direct.answer or (m.alias == alias and (
                m.tools_with_thinking or not direct.params.get('enable_thinking')))
        ) for m in self.models.values())
        return self.resolve(alias, direct.effort, True) if compatible or needs_tools else direct

    def public_models(self) -> list[ModelInfo]:
        result = []
        for model in self.models.values():
            reason = self.unavailable_reason(model)
            result.append(ModelInfo(alias=model.alias, label=model.label, enabled=reason is None,
                                    reason=reason, tools=model.tools, efforts=model.efforts))
        return result
