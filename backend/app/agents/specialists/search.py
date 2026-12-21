from .base import Work, graph


def build(work: Work):
    async def lookup(state):
        return {'material': await work.read()}

    async def verify(state):
        return {'text': await work.generate('核对网页的相关性与时效。证据不足要说明，按 [网页 N] 引用，不输出网址。',
                                            state['material'])}
    return graph(lookup=lookup, verify=verify)
