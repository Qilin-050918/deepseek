from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class State(TypedDict, total=False):
    instruction: str
    material: str
    text: str
    image: dict | None


@dataclass(frozen=True)
class Work:
    generate: Callable[[str, str], Awaitable[str]]
    read: Callable[[], Awaitable[str]] | None = None
    materials: tuple[str, ...] = ()


def graph(**steps):
    builder = StateGraph(State)
    previous = START
    for name, action in steps.items():
        builder.add_node(name, action)
        builder.add_edge(previous, name)
        previous = name
    builder.add_edge(previous, END)
    # 子图的输入已经裁剪；不继承父图的检查点命名空间。
    return builder.compile(checkpointer=False)
