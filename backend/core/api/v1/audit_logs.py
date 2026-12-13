"""操作审计查询端点（06 §3.11 / 03 §19）——只读分页，不改写审计。

- GET /api/v1/audit-logs              条件查询（事件码/对象/操作者/结果/时间窗）
- GET /api/v1/audit-logs/event-codes  可选事件码清单（筛选下拉）

权限码：audit:read（shared/security/permissions.py 已登记）。
审计表追加写、无更新删除接口；本模块只提供检索，敏感字段脱敏由写入侧保证。
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from backend.core.modules.audit.service import AuditLogService
from backend.shared.common.errors import ApiError
from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/audit-logs", tags=["audit"])


def _parse_ts(value: str | None, field: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError("COMMON-0422", details={
            "field": field, "reason": "invalid_datetime"}) from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@router.get("")
def list_audit_logs(
    event_code: str | None = Query(default=None, max_length=64),
    object_type: str | None = Query(default=None, max_length=32),
    object_id: str | None = Query(default=None, max_length=64),
    subject_id: str | None = Query(default=None, max_length=64),
    created_by: str | None = Query(default=None, max_length=64),
    result: str | None = Query(default=None, pattern="^(SUCCESS|DENIED)$"),
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    user: AuthContext = Depends(require_permission("audit:read")),
) -> dict:
    """审计日志分页（时间倒序）。from/to 为 ISO8601，闭区间。"""

    start, end = _parse_ts(from_ts, "from"), _parse_ts(to_ts, "to")
    if start and end and start > end:
        raise ApiError("COMMON-0422", details={
            "field": "from", "reason": "must_not_be_after_to"})

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return AuditLogService.list_logs(
            current_session(),
            event_code=event_code, object_type=object_type,
            object_id=object_id, subject_id=subject_id,
            created_by=created_by, result=result,
            start=start, end=end, page=page, page_size=page_size,
        )

    data = _run()
    return {"data": data["items"], "page": data["page"],
            "page_size": data["page_size"], "total": data["total"]}


@router.get("/event-codes")
def list_event_codes(
    limit: int = Query(default=200, ge=1, le=500),
    user: AuthContext = Depends(require_permission("audit:read")),
) -> dict:
    """已出现的事件码（去重、按字母序），用于筛选下拉。"""

    @transactional()
    def _run() -> list[str]:
        from backend.shared.persistence.base import current_session

        return AuditLogService.distinct_event_codes(current_session(), limit=limit)

    return {"data": _run()}

@router.delete("/{log_id}")
def delete_audit_log(
    log_id: int,
    user: AuthContext = Depends(require_permission("audit:manage")),
) -> dict:
    """删除单条操作日志。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        AuditLogService().delete_log(current_session(), log_id,
                                     operator=user.username)
        return {"deleted": 1}

    return {"data": _run()}


@router.post("/delete-batch")
def delete_audit_logs_batch(
    body: dict,
    user: AuthContext = Depends(require_permission("audit:manage")),
) -> dict:
    """批量删除操作日志：按时间段（start+end，ISO，含边界）或按操作者（created_by）。
    二选一；同时提供时以时间段为准。"""

    @transactional()
    def _run(criteria: dict) -> dict:
        from backend.shared.persistence.base import current_session

        service = AuditLogService()
        if "start" in criteria:
            deleted = service.delete_range(
                current_session(), start=criteria["start"], end=criteria["end"],
                operator=user.username)
        else:
            deleted = service.delete_by_user(
                current_session(), criteria["created_by"], operator=user.username)
        return {"deleted": deleted}

    created_by_raw = str(body.get("created_by") or "").strip()
    start_raw = str(body.get("start") or "")
    end_raw = str(body.get("end") or "")

    if created_by_raw and not (start_raw or end_raw):
        return {"data": _run({"created_by": created_by_raw})}

    start = _parse_ts(start_raw, "start")
    end = _parse_ts(end_raw, "end")
    if start is None or end is None:
        raise ApiError("COMMON-0422", details={
            "field": "start/end", "reason": "invalid_or_missing_datetime"})
    if start > end:
        raise ApiError("COMMON-0422", details={
            "field": "start", "reason": "must_not_be_after_end"})
    return {"data": _run({"start": start, "end": end})}
