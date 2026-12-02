"""engines/task：任务引擎（job 领取/租约/execution_token/guarded_write/outbox）。

详设 02 §9；状态机 04 §1 v1.4。禁止 import backend.core.modules（import-linter）。
"""

from backend.core.engines.task.engine import (
    ACTIVE_STATES,
    CANCELED,
    FAILED,
    PENDING,
    RETRYING,
    RUNNING,
    SUCCEEDED,
    TERMINAL_STATES,
    UNKNOWN,
    ClaimedJob,
    TaskEngine,
    TaskStateError,
    TASK_TRANSITIONS,
)
from backend.core.engines.task.outbox import (
    BuiltinAckPort,
    DeliveryOutcome,
    OutboxEngine,
    OutboxPort,
    get_port,
    register_port,
)

__all__ = [
    "ACTIVE_STATES",
    "BuiltinAckPort",
    "CANCELED",
    "ClaimedJob",
    "DeliveryOutcome",
    "FAILED",
    "OutboxEngine",
    "OutboxPort",
    "PENDING",
    "RETRYING",
    "RUNNING",
    "SUCCEEDED",
    "TERMINAL_STATES",
    "TASK_TRANSITIONS",
    "TaskEngine",
    "TaskStateError",
    "UNKNOWN",
    "get_port",
    "register_port",
]
