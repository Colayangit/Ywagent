"""diagnosis.execute（M1-DG-03）：q.diagnosis 消费入口（薄包装，逻辑在 orchestrator）。"""

from __future__ import annotations

from backend.core.workers.base import ContextTask
from backend.core.workers.celery_app import celery_app


@celery_app.task(base=ContextTask, name="diagnosis.execute")
def diagnosis_execute(job_id: int) -> str:
    """领取 job（SKIP LOCKED）并编排诊断；返回终态。"""
    from backend.core.modules.diagnosis.orchestrator import execute_job
    from backend.shared.persistence.base import transactional

    @transactional()
    def _run() -> str:
        from backend.shared.persistence.base import current_session

        return execute_job(current_session(), job_id)

    return _run()
