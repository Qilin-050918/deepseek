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

    return [search]
