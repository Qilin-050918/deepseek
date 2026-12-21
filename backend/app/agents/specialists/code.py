from .base import Work, graph


def build(work: Work):
    async def analyze(state):
        return {'text': await work.generate('仅生成代码或静态分析输入，解释错误与建议。不能执行代码或声称已运行。',
                                            '\n'.join(work.materials))}
    return graph(analyze=analyze)
