from dataclasses import dataclass, field
from threading import Lock
from typing import Literal


@dataclass
class Budget:
    """同一候选的所有节点共用；外部调用前扣减，失败也不退回。"""
    tools: int = 0
    generations: int = 0
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def reserve(self, kind: Literal['tool', 'generation']) -> bool:
        with self._lock:
            if kind == 'tool' and self.tools < 6:
                self.tools += 1
                return True
            if kind == 'generation' and self.generations < 12:
                self.generations += 1
                return True
            return False
