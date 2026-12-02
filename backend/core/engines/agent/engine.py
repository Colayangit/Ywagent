"""智能体引擎（LangGraph 编排/BizCheckpointSaver/Interrupt/节点协议）——占位实现（骨架阶段；详设 02 §1）。"""

from __future__ import annotations


class AgentRuntimeStub:
    """占位实现（实现落地见 02 §1；组合根 register_engines 注册）。"""

    def start_run(self, session_id: str, capability: str, input_payload: dict) -> str:
        raise NotImplementedError

    def resume_from_interrupt(self, run_id: str, resume_payload: dict) -> str:
        raise NotImplementedError

    def stream_events(self, run_id: str):
        raise NotImplementedError
