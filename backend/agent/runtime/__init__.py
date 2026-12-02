"""智能体运行时（02 §1）：LangGraph 状态图、NodeWrapper、SSE 发射、RevocationGuard。

首期不用 Interrupt，checkpoint 只在进程内（02 §1.5）。本包只做编排与状态管理，
业务能力一律经 backend/shared/contracts 调用 core。
"""
