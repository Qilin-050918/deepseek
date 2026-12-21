"""先检查完整依赖图，再有限并发。只有已成功的前置任务能提供输入。"""
import asyncio
from time import monotonic

from app.agents.roles import Task, TaskResult, Unavailable, counts, report, run_task
from app.agents.state import TaskContext


def validate(tasks: list[Task]):
    ids = {task.id for task in tasks}
    if len(tasks) > 12 or len(ids) != len(tasks):
        raise ValueError('任务过多或编号重复')
    pending = {t.id: set(t.depends_on) for t in tasks}
    if any(not deps <= ids for deps in pending.values()):
        raise ValueError('未知的前置任务')
    while pending:
        ready = {key for key,deps in pending.items() if not deps}
        if not ready:
            raise ValueError('存在循环依赖')
        pending = {key: deps-ready for key,deps in pending.items() if key not in ready}


async def execute(ctx: TaskContext, tasks: list[Task]) -> dict[str, TaskResult]:
    validate(tasks)
    results: dict[str, TaskResult] = {}
    pending = {t.id:t for t in tasks}
    active: dict[asyncio.Task, Task] = {}
    stop = asyncio.create_task(ctx.cancelled.wait())

    async def perform(task):
        if ctx.cancelled.is_set():
            raise asyncio.CancelledError
        info = dict(node='specialist', task_id=task.id, role=task.role, depends_on=task.depends_on)
        start = monotonic()
        report(ctx, 'node.started', **info, model=ctx.route.alias)
        deps = [results[key] for key in task.depends_on]
        if any(d.status != 'completed' for d in deps):
            result = TaskResult(task.id, 'skipped', '依赖任务未完成，已跳过。')
        else:
            try:
                result = await run_task(ctx, task, deps)
            except Unavailable as exc:
                result = TaskResult(task.id, 'failed', str(exc))
            except Exception:
                result = TaskResult(task.id, 'failed', '专项任务失败，未取得可靠结果。')
        info.update(elapsed_ms=round((monotonic()-start)*1000), **counts(ctx))
        if result.status == 'completed':
            report(ctx, 'node.completed', **info, total_tokens=result.tokens)
        else:
            report(ctx, 'node.failed', **info, message=result.text, skipped=result.status=='skipped')
        return result

    try:
        while (pending or active) and not ctx.cancelled.is_set():
            for task in list(pending.values()):
                if len(active) >= 2 or any(t.role == 'image' for t in active.values()):
                    break
                if not all(key in results for key in task.depends_on):
                    continue
                # 写入能力按服务端角色判断，不能由模型自行声明为只读。
                if task.role == 'image' and active:
                    break
                del pending[task.id]
                active[asyncio.create_task(perform(task))] = task
            done, _ = await asyncio.wait([stop, *active], return_when=asyncio.FIRST_COMPLETED)
            if stop in done:
                break
            for future in done:
                task = active.pop(future)
                results[task.id] = future.result()
    finally:
        for future in [stop, *active]:
            future.cancel()
        await asyncio.gather(stop, *active, return_exceptions=True)
    return {t.id: results[t.id] for t in tasks if t.id in results}
