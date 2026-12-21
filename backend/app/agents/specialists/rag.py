from .base import Work, graph


def build(work: Work):
    async def retrieve(state):
        return {'material': await work.read()}

    async def check(state):
        return {'text': await work.generate('只依据命中的知识库原文查证，保留资料编号 [资料 N]；没有依据时明确说明。',
                                            state['material'])}
    return graph(retrieve=retrieve, check=check)
