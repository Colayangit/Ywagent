"""工具引擎（ToolRegistry/ToolExecutor/工具协议）——占位实现（骨架阶段；详设 02 §3）。"""

from __future__ import annotations


class ToolEngineStub:
    """占位实现（实现落地见 02 §3）。"""

    def register(self, spec: dict) -> None:
        raise NotImplementedError

    def execute(self, tool_name: str, arguments: dict, context: dict) -> dict:
        raise NotImplementedError
