import json

from langchain.tools import BaseTool, tool

from app.agents.search import search_public
from app.agents.state import TaskContext


def allowed(ctx: TaskContext) -> list[BaseTool]:
    if ctx.scope.user_id != ctx.chat.user_id or ctx.run.chat_id != ctx.chat.id or ctx.run.user_id != ctx.scope.user_id:
        return []

    @tool('search_public')
    async def search(query: str) -> str:
        """用本轮问题中的公开关键词查找时效信息。只传必要词语，不能传历史、附件或私人信息。"""
        results = await search_public(query, ctx)
        start = len(ctx.sources) + 1
        ctx.sources.extend(results)
        return json.dumps([{'id': i, 'title': source.title, 'content': source.content}
                           for i, source in enumerate(results, start)], ensure_ascii=False)

    result = [search]
    if ctx.retrieve is not None:
        @tool('search_knowledge')
        async def knowledge(query: str) -> str:
            """用户提及讲义、文件或所选知识库时检索原文。只传检索词，不指定用户或库。"""
            from app.agents.search import SearchFailure
            try:
                hits = await ctx.retrieve(query)
            except Exception:
                raise SearchFailure('知识库暂时不可用，无法核实资料。') from None
            if not hits:
                raise SearchFailure('在所选知识库中未找到匹配资料。')
            items = []
            for hit in hits:
                if hit not in ctx.documents:
                    ctx.documents.append(hit)
                items.append(dict(id=ctx.documents.index(hit) + 1, title=hit.title, locator=hit.locator, text=hit.text))
            return '引用原文时使用 [资料 N]：' + json.dumps(items, ensure_ascii=False)
        result.append(knowledge)

    if ctx.temporary or ctx.recall is None:
        return result

    @tool('recall_memory')
    async def memory(query: str) -> str:
        """用户询问已保存的偏好时，按关键词只读检索其本人的长期记忆。不可用于写入。"""
        return json.dumps(await ctx.recall(query[:1000]), ensure_ascii=False)

    return [*result, memory]
