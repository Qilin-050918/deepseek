from .base import Work, graph


def build(work: Work):
    def organize(state):
        return {'material': '\n'.join(work.materials)}

    async def analyze(state):
        return {'text': await work.generate('比较附件、表格、OCR 与转写资料，区分原文和节选，保留页码、时间及 [资料 N]。',
                                            state['material'])}
    return graph(organize=organize, analyze=analyze)
