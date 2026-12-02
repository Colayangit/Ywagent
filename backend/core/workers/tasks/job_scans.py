"""job.pending_rescan / job.retry_due（beat，06 §13.10）：队列消息丢失兜底。

- pending_rescan：PENDING 超 60s 未领（含 submit 后投递失败）→ 重新投递唤醒信号。
- retry_due：RETRYING 且 next_retry_at 到期 → 投递唤醒信号（claim WHERE 过滤到期）。
job/outbox 主记录为权威，队列消息只是唤醒信号（02 §9.1）。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text

from backend.core.workers.base import ContextTask
from backend.core.workers.celery_app import celery_app


def rescan_pending(session: Any, stale_s: int = 60) -> int:
    """补投超时 PENDING 任务；返回补投条数。"""
    rows = session.execute(
        text(
            """
            SELECT job_id, queue FROM job
            WHERE status = 'PENDING'
              AND (lease_until IS NULL OR lease_until < now())
              AND updated_at < now() - make_interval(secs => :stale)
            LIMIT 200
            """
        ),
        {"stale": stale_s},
    ).fetchall()
    _wake(rows)
    return len(rows)


def wake_retry_due(session: Any) -> int:
    """唤醒到期 RETRYING 任务；返回条数。"""
    rows = session.execute(
        text(
            """
            SELECT job_id, queue FROM job
            WHERE status = 'RETRYING'
              AND next_retry_at IS NOT NULL AND next_retry_at <= now()
            LIMIT 200
            """
        )
    ).fetchall()
    _wake(rows)
    return len(rows)


def _wake(rows: list) -> None:
    try:

        for job_id, queue in rows:
            celery_app.send_task("job.execute", args=[job_id], queue=queue or "q.task")
    except Exception:
        logging.getLogger(__name__).debug("wake failed", exc_info=True)


@celery_app.task(base=ContextTask, name="job.pending_rescan")
def pending_rescan() -> int:
    from backend.shared.persistence import current_session, transactional

    @transactional()
    def _run() -> int:
        return rescan_pending(current_session())

    return _run()


@celery_app.task(base=ContextTask, name="job.retry_due")
def retry_due() -> int:
    from backend.shared.persistence import current_session, transactional

    @transactional()
    def _run() -> int:
        return wake_retry_due(current_session())

    return _run()
