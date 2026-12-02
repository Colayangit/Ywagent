"""AuditRecorder（M0-AU-01，03 §19）：统一审计登记。

- record(session, ...)：security-critical 类（登录成功/授权变更/发布回滚/审批/对账裁决），
  与业务变更同事务，业务回滚则审计回滚。
- record_standalone(...)：拒绝类（登录失败 AUTH-1xxx、越权拒绝 AUTH-1403/COMMON-0403），
  REQUIRES_NEW 独立事务提交，不随被拒业务事务回滚（new Session，与本任务卡口径一致）。
"""

from __future__ import annotations

from typing import Any

from backend.core.modules.audit.models import AuditLog
from backend.shared.common.logging import request_id_var
from backend.shared.persistence import transactional
from backend.shared.persistence.base import current_session


def record(
    session: Any,
    *,
    event_code: str,
    subject_type: str | None = None,
    subject_id: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    result: str = "SUCCESS",
    detail: dict[str, Any] | None = None,
    request_id: str | None = None,
    created_by: str = "system",
) -> AuditLog:
    """同事务版本：把审计行挂到调用方事务（session 必传，随业务一起提交/回滚）。"""
    entry = AuditLog(
        event_code=event_code,
        subject_type=subject_type,
        subject_id=str(subject_id) if subject_id is not None else None,
        object_type=object_type,
        object_id=str(object_id) if object_id is not None else None,
        detail_json=detail,
        result=result,
        request_id=request_id or request_id_var.get(),
        created_by=created_by,
    )
    session.add(entry)
    return entry


@transactional("REQUIRES_NEW")
def record_standalone(
    *,
    event_code: str,
    subject_type: str | None = None,
    subject_id: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    result: str = "DENIED",
    detail: dict[str, Any] | None = None,
    request_id: str | None = None,
    created_by: str = "system",
) -> int:
    """独立事务版本（REQUIRES_NEW）：拒绝类审计，业务回滚也不丢。返回 log_id。"""
    session = current_session()
    assert session is not None  # @transactional 保证
    entry = record(
        session,
        event_code=event_code,
        subject_type=subject_type,
        subject_id=subject_id,
        object_type=object_type,
        object_id=object_id,
        result=result,
        detail=detail,
        request_id=request_id,
        created_by=created_by,
    )
    session.flush()
    return int(entry.log_id)


class AuditRecorder:
    """面向 Service 的门面（03 §19 AuditRecorder）。"""

    record = staticmethod(record)
    record_standalone = staticmethod(record_standalone)
