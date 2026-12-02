"""assistant 域 REST 端点（M2-AC-01；07 §2.0）——Router 只做参数校验与 Service 调用。

- PUT  /api/v1/assistant/config   保存草稿（assistant:manage）
- POST /api/v1/assistant/publish  发布：release_record(ASSISTANT) 快照 + 指针切换
- GET  /api/v1/assistant/active   活动发布快照（无活动发布 → data: null，运行时走内置默认）
权限码：assistant:manage（shared/security/permissions.py 已登记，M2）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/assistant", tags=["assistant"])


def _svc():
    from backend.core.modules.assistant.service import AssistantService

    return AssistantService()


class AssistantConfigIn(BaseModel):
    """草稿保存请求体（06 §2.1 简版编制）。"""

    name: str = Field(min_length=1, max_length=128)
    capability_routes: dict[str, str] = Field(default_factory=dict)
    knowledge_set_ids: list[int] = Field(default_factory=list)
    tool_enabled: dict[str, Any] = Field(default_factory=dict)
    prompt_template_ref: str | None = Field(default=None, max_length=128)
    config_id: int | None = None


class PublishIn(BaseModel):
    """发布请求体。"""

    config_id: int


@router.put("/config")
def save_config(
    body: AssistantConfigIn,
    user: AuthContext = Depends(require_permission("assistant:manage")),
) -> dict:
    """保存草稿（新建或全量覆盖；已发布配置再保存 = 开下一版草稿）。"""

    @transactional()
    def _run() -> dict:
        return _svc().save_draft(
            name=body.name, capability_routes=body.capability_routes,
            knowledge_set_ids=body.knowledge_set_ids,
            tool_enabled=body.tool_enabled,
            prompt_template_ref=body.prompt_template_ref,
            config_id=body.config_id,
            operator=user.username or "api",
        )

    return {"data": _run()}


@router.post("/publish")
def publish_config(
    body: PublishIn,
    user: AuthContext = Depends(require_permission("assistant:manage")),
) -> dict:
    """发布：release_record(ASSISTANT) 不可变快照 + 活动指针切换（同事务）。"""

    @transactional()
    def _run() -> dict:
        return _svc().publish(body.config_id, operator=user.username or "api")

    return {"data": _run()}


@router.get("/active")
def active_config(
    user: AuthContext = Depends(require_permission("assistant:manage")),
) -> dict:
    """活动发布快照（指针投影）；无活动发布 → data null（运行时内置默认）。"""

    @transactional()
    def _run() -> dict | None:
        return _svc().active_snapshot()

    return {"data": _run()}
