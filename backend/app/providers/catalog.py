import tomllib
from pathlib import Path

from app.providers.types import ModelInfo, ModelRoute, ModelSpec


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

    def resolve(self, alias: str, effort: str, needs_tools: bool) -> ModelRoute:
        model = self.models.get(alias)
        if model is None:
            raise ValueError('未知模型别名')
        if reason := self.unavailable_reason(model):
            raise ValueError(reason)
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
