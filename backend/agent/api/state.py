"""Agent API：运行时组件装配点（M2-SSE-02/03/04）。

生产由 bootstrap/composition.build_agent 调 set_runtime()；测试直接 set_runtime()
注入配置好的 AgentRuntime（真金仓 + 真 Redis + fake 契约）。
"""

from __future__ import annotations

from typing import Any

from backend.shared.common.errors import ApiError

_runtime: Any = None


def set_runtime(runtime: Any) -> None:
    """组合根 / 测试装配入口（幂等覆盖）。"""
    global _runtime
    _runtime = runtime


def get_runtime() -> Any:
    if _runtime is None:
        raise ApiError("COMMON-0503", details={"reason": "agent_runtime_unbound"})
    return _runtime
