"""asset 端点（M1-AS-01；07 §2.0 任务卡口径）。

- POST /assets：登记资产（首期六类 + 别名）。
- POST /assets/resolve：映射解析（唯一命中 asset_id；MULTI/ZERO 落待处理返回 null）。
- GET /asset-match-pending：待人工绑定列表。
- POST /asset-match-pending/{id}/bind：人工绑定。
权限：asset:manage（backend/shared/security/permissions.py）。
Router 只做参数校验与 Service 调用（AGENTS.md 原则 6）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend.core.modules.asset.service import AssetService
from backend.shared.security.deps import require_permission

router = APIRouter(prefix="/assets", tags=["asset"])

_match = match_router = APIRouter(prefix="/asset-match-pending", tags=["asset"])


class AssetCreateIn(BaseModel):
    """资产登记（asset_type 限首期六类）。"""

    asset_type: str = Field(max_length=32)
    name: str = Field(max_length=256)
    source_type: str = Field(max_length=64)
    external_key: str = Field(max_length=256)
    environment: str = Field(default="default", max_length=64)
    business: str | None = Field(default=None, max_length=128)
    managed_by: str | None = Field(default=None, max_length=128)
    located_in: str | None = Field(default=None, max_length=128)
    aliases: list[str] | None = None


@router.post("")
def create_asset(
    body: AssetCreateIn,
    user: Any = Depends(require_permission("asset:manage")),
) -> dict:
    """登记资产与跨源别名（UX(source_type, external_key, environment)）。"""
    return {"data": AssetService().register_asset(
        body.asset_type, body.name, body.source_type, body.external_key,
        environment=body.environment, business=body.business,
        managed_by=body.managed_by, located_in=body.located_in,
        aliases=body.aliases,
        operator=getattr(user, "username", None) or "operator",
    )}


class ResolveIn(BaseModel):
    """映射解析（方案 §4.2 三分支）。"""

    source_type: str = Field(max_length=64)
    external_key: str = Field(max_length=256)
    environment: str = Field(default="default", max_length=64)
    raw: dict | None = None


@router.post("/resolve")
def resolve_asset(
    body: ResolveIn,
    _user: Any = Depends(require_permission("asset:manage")),
) -> dict:
    """唯一命中返回 asset_id；MULTI/ZERO 写待处理队列并返回 asset_id=null。"""
    asset_id = AssetService().resolve_asset(
        body.source_type, body.external_key,
        environment=body.environment, raw=body.raw,
    )
    return {"data": {"asset_id": asset_id}}


@_match.get("")
def list_pending(
    _user: Any = Depends(require_permission("asset:manage")),
) -> dict:
    """待人工绑定列表（PENDING）。"""
    rows = AssetService().list_pending()
    return {"data": rows, "page": 1, "page_size": len(rows), "total": len(rows)}


class BindIn(BaseModel):
    asset_id: int


@_match.post("/{pending_id}/bind")
def bind_pending(
    pending_id: int,
    body: BindIn,
    user: Any = Depends(require_permission("asset:manage")),
) -> dict:
    """人工绑定待处理项（PENDING → RESOLVED）。"""
    return {"data": AssetService().bind_pending(
        pending_id, body.asset_id,
        operator=getattr(user, "username", None) or "operator",
    )}
