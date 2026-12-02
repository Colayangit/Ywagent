"""启动装配（01 §5 Composition Root：步骤 3/4 失败退出非零，5~8 degraded 继续启动）。"""

from backend.bootstrap.lifecycle import (
    FatalBootstrapError,
    BootstrapResult,
    run_bootstrap,
)
from backend.bootstrap.composition import build_agent, register_engines
from backend.shared.interfaces import EngineContainer

__all__ = [
    "FatalBootstrapError",
    "BootstrapResult",
    "run_bootstrap",
    "register_engines",
    "build_agent",
    "EngineContainer",
]
