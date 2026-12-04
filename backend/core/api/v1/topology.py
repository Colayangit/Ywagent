"""topology 端点（M1-AS-02/03；07 §2.2，任务卡口径）。

- POST /topology/import-yaml：YAML 导入（显式 publish 参数，false=只构建到 READY，
  true=构建+发布，同事务激活）。
- GET /topology/active：active_build_id 与统计。
权限：topology:read / topology:publish（backend/shared/security/permissions.py）。
Router 只做参数校验与 Service 调用（AGENTS.md 原则 6）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.core.modules.topology.service import TopologyService
from backend.shared.security.deps import require_permission

router = APIRouter(prefix="/topology", tags=["topology"])


class ImportYamlIn(BaseModel):
    """YAML 导入请求（assets + relations；publish 显式发布开关）。"""

    yaml: str
    publish: bool = False


class PreviewYamlIn(BaseModel):
    yaml: str


class RevisionIn(BaseModel):
    expected_revision: int


class PurgeIn(BaseModel):
    retention_days: int = 30


def _operator(user: Any) -> str:
    return getattr(user, "username", None) or "operator"


@router.post("/import-yaml")
def import_yaml(
    body: ImportYamlIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """导入资产与 DEPENDS_ON 等关系 → 构建 → 校验 →（可选）发布激活。"""
    result = TopologyService().import_assets_yaml(
        body.yaml, publish=body.publish,
        operator=_operator(user),
    )
    return {"data": result}


@router.post("/preview")
def preview_yaml(
    body: PreviewYamlIn,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    """五 Tab 预览：数据预览/资产匹配/关系预览（只读，不写库不写图）。"""
    return {"data": TopologyService().preview_yaml(body.yaml, operator=_operator(user))}


@router.get("/builds")
def list_builds(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    status: str | None = None,
    _user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """构建记录 Tab：版本列表（新构建在前，含 ACTIVE/SUPERSEDED 投影）。"""
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        return TopologyService().list_builds(
            current_session(), status=status, page=page, page_size=page_size)

    data = _run()
    return {"data": data["items"], "page": data["page"],
            "page_size": data["page_size"], "total": data["total"]}


@router.get("/builds/{build_id}")
def get_build(
    build_id: int,
    _user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """构建详情（计数/校验报告/revision/投影）。"""
    return {"data": TopologyService().get_build(build_id)}


@router.post("/builds/{build_id}/publish")
def publish_build(
    build_id: int,
    body: RevisionIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """发布 READY 批次（CAS + 指针切换 + 激活历史，同事务）。"""
    return {"data": TopologyService().publish_build(
        build_id, expected_revision=body.expected_revision,
        operator=_operator(user))}


@router.post("/builds/{build_id}/abort")
def abort_build(
    build_id: int,
    body: RevisionIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """人工中止（BUILDING/READY → ABORTED，清理批次 + 审计）。"""
    return {"data": TopologyService().abort_build(
        build_id, expected_revision=body.expected_revision,
        operator=_operator(user))}


@router.get("/graph")
def read_graph(
    build_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=500),
    _user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """拓扑浏览 Tab：指定/活动批次的节点与边（只读、上限 500）。"""
    return {"data": TopologyService().read_graph(build_id, limit=limit)}


@router.post("/purge")
def purge_builds(
    body: PurgeIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """旧版本清理（beat graph.build_purge 的手动入口，引用检查后清理）。"""
    return {"data": TopologyService().purge_expired(
        retention_days=body.retention_days, operator=_operator(user))}


@router.get("/active")
def active_topology(
    _user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """当前活动图谱版本指针（active_build_id + 统计）。"""
    return {"data": TopologyService().active_topology()}
