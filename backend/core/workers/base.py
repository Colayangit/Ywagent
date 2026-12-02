"""Celery 任务基类（M0-SH-04）：任务执行前恢复 request_id 到 logging contextvars。

约定（README §4.6、01 §8.1）：
- HTTP 侧 request_id 由中间件从 X-Request-ID 写入 contextvars；
- Celery 侧从任务参数（request_id / job_id / outbox_id）或 job 记录恢复；
- 任务结束后 reset contextvar，避免 worker 复用线程/协程时串号。
"""

from __future__ import annotations

import logging
from typing import Any

from celery import Task

from backend.shared.common.logging import request_id_var

logger = logging.getLogger(__name__)


def _restore_from_job_record(job_id: Any) -> str | None:
    """尝试从 job 记录读 request_id；任何失败都静默降级（骨架期 job 表可能无该列）。"""
    if job_id is None:
        return None
    try:
        from sqlalchemy import text

        from backend.shared.persistence import current_session

        session = current_session()
        row = session.execute(
            text("SELECT request_id FROM job WHERE job_id = :jid"),
            {"jid": job_id},
        ).fetchone()
        if row and row[0]:
            return str(row[0])
    except Exception:
        logger.debug("restore request_id from job record failed", exc_info=True)
    return None


class ContextTask(Task):  # type: ignore[misc]
    """所有 worker 任务的基类：run 前恢复 request_id，结束后清理。"""

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        request_id = (
            kwargs.get("request_id")
            or kwargs.get("job_id") and _restore_from_job_record(kwargs["job_id"])
            or (args and _restore_from_job_record(args[0]))
            or "-"
        )
        token = request_id_var.set(str(request_id))
        try:
            return super().__call__(*args, **kwargs)
        finally:
            request_id_var.reset(token)
