"""Outbox REST 端点（07 §2.0/§2.8，M0-TK-06）：投递人工对账。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend.core.modules.task.service import TaskService
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/outbox", tags=["task"])


class OutboxReconcileIn(BaseModel):
    """outbox 人工对账入参（07 §2.8）：CONFIRMED / RETRY（回 PENDING 重投）/ ABANDONED。"""

    conclusion: Literal["CONFIRMED", "RETRY", "ABANDONED"]
    basis: str = Field(min_length=1, max_length=2000)
    external_ref: str | None = Field(default=None, max_length=128)
    expected_revision: int = Field(ge=1)


@router.post("/{outbox_id}/reconcile")
def reconcile_outbox(
    outbox_id: int,
    body: OutboxReconcileIn,
    user: AuthContext = Depends(require_permission("outbox:reconcile")),
) -> dict:
    """outbox 人工对账（走 outbox.reconcile；并发唯一约束后到者 409 COMMON-1409）。"""
    return {"data": TaskService().reconcile_outbox(
        outbox_id,
        expected_revision=body.expected_revision,
        conclusion=body.conclusion,
        basis=body.basis,
        external_ref=body.external_ref,
        operator=user.username or "operator",
    )}
