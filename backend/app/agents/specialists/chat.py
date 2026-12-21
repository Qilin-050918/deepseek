from .base import Work, graph


def build(work: Work):
    async def write(state):
        memory = await work.read() if work.read else ''
        return {'text': await work.generate('负责问答、写作或总结。只使用明确提供的资料。', memory)}
    return graph(write=write)
