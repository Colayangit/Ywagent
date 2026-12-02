"""证据引擎（快照/指纹/回放两模式/归档回读）——占位实现（骨架阶段；详设 02 §6）。"""

from __future__ import annotations


class EvidenceEngineStub:
    """占位实现（实现落地见 02 §6）。"""

    def build_snapshot(self, incident_ref: dict, window: dict) -> dict:
        raise NotImplementedError

    def replay(self, snapshot_id: str, mode: str) -> dict:
        raise NotImplementedError
