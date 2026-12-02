"""记忆引擎（三类记忆+候选快照 candidate_set）——占位实现（骨架阶段；详设 02 §2）。"""

from __future__ import annotations


class MemoryEngineStub:
    """占位实现（实现落地见 02 §2）。"""

    def load_state(self, session_id: str) -> dict:
        raise NotImplementedError

    def save_state(self, session_id: str, state: dict, expected_revision: int) -> None:
        raise NotImplementedError
