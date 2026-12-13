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
from pydantic import BaseModel, Field

from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.topology.relation_sources import (
    GraphRelationSourceService,
)
from backend.core.modules.topology.service import TopologyService
from backend.shared.common.errors import ApiError
from backend.shared.security.deps import AuthContext, require_permission
from backend.shared.persistence.base import transactional, current_session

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


class RelationSourceIn(BaseModel):
    """关系接入配置：数据源 + 取数配置 + 字段映射（不保存业务数据行）。"""

    name: str = Field(min_length=1, max_length=128)
    datasource_id: int = Field(ge=1)
    config_json: dict = Field(default_factory=dict)
    mapping_json: dict = Field(default_factory=dict)
    status: str = Field(default="ACTIVE", pattern="^(ACTIVE|DISABLED)$")


class RelationSourcePatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    datasource_id: int | None = Field(default=None, ge=1)
    config_json: dict | None = None
    mapping_json: dict | None = None
    status: str | None = Field(default=None, pattern="^(ACTIVE|DISABLED)$")
    expected_revision: int = Field(ge=1)


class RelationBuildIn(BaseModel):
    publish: bool = False


class RelationDraftIn(BaseModel):
    """未保存预览：与保存请求同构，但不产生关系来源记录。"""

    datasource_id: int = Field(ge=1)
    config_json: dict = Field(default_factory=dict)
    mapping_json: dict = Field(default_factory=dict)
    name: str = Field(default="草稿", max_length=128)


def _operator(user: Any) -> str:
    return getattr(user, "username", None) or "operator"


def _assert_datasource_visible(session: Any, user: Any, datasource_id: int) -> None:
    """关系接入配置读写的 DATASOURCE 数据范围守卫。"""
    from backend.core.modules.datasource.service import DataSourceService

    DataSourceService.assert_visible(session, user.user_id, int(datasource_id))


def _datasource_allowed(session: Any, user: Any) -> list[int] | None:
    from backend.core.modules.datasource.service import DataSourceService

    return DataSourceService.visible_scope(session, user.user_id)


@router.post("/import-yaml")
def import_yaml(
    body: ImportYamlIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """导入对象与 DEPENDS_ON 等关系 → 构建 → 校验 →（可选）发布激活。"""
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
    """五 Tab 预览：数据预览/节点对象/关系预览（只读，不写库不写图）。"""
    return {"data": TopologyService().preview_yaml(body.yaml, operator=_operator(user))}


@router.get("/relation-sources")
def list_relation_sources(
    user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """关系接入列表（按 DATASOURCE 数据范围裁剪）。"""
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> list[dict]:
        session = current_session()
        rows = GraphRelationSourceService().list_sources()
        scope = _datasource_allowed(session, user)
        if scope is None:
            return rows
        allowed = {int(i) for i in scope}
        return [r for r in rows if int(r.get("datasource_id") or 0) in allowed]

    return {"data": _run()}


@router.post("/relation-sources")
def create_relation_source(
    body: RelationSourceIn,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        _assert_datasource_visible(session, user, body.datasource_id)
        return GraphRelationSourceService().create_source(
            name=body.name, datasource_id=body.datasource_id,
            config=body.config_json, mapping=body.mapping_json,
            status=body.status, operator=_operator(user))

    return {"data": _run()}


@router.post("/relation-sources/preview-draft")
def preview_relation_draft(
    body: RelationDraftIn,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    """未保存预览：当前表单参数实时取数，不落库、不写图。"""
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        _assert_datasource_visible(session, user, body.datasource_id)
        return GraphRelationSourceService().preview_draft(
            datasource_id=body.datasource_id, config=body.config_json,
            mapping=body.mapping_json, name=body.name)

    return {"data": _run()}


@router.get("/relation-sources/{relation_source_id}")
def get_relation_source(
    relation_source_id: int,
    user: Any = Depends(require_permission("topology:read")),
) -> dict:
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        data = GraphRelationSourceService().get_source(relation_source_id)
        _assert_datasource_visible(session, user, data["datasource_id"])
        return data

    return {"data": _run()}


@router.patch("/relation-sources/{relation_source_id}")
def update_relation_source(
    relation_source_id: int,
    body: RelationSourcePatchIn,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    values = {k: v for k, v in body.model_dump().items()
              if k != "expected_revision" and v is not None}
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        current = GraphRelationSourceService().get_source(relation_source_id)
        _assert_datasource_visible(session, user, current["datasource_id"])
        if values.get("datasource_id") is not None:
            _assert_datasource_visible(session, user, values["datasource_id"])
        return GraphRelationSourceService().update_source(
            relation_source_id, values=values,
            expected_revision=body.expected_revision, operator=_operator(user))

    return {"data": _run()}


@router.delete("/relation-sources/{relation_source_id}")
def delete_relation_source(
    relation_source_id: int,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> None:
        session = current_session()
        current = GraphRelationSourceService().get_source(relation_source_id)
        _assert_datasource_visible(session, user, current["datasource_id"])
        GraphRelationSourceService().delete_source(
            relation_source_id, operator=_operator(user))

    _run()
    return {"data": {"deleted": relation_source_id}}


@router.post("/relation-sources/{relation_source_id}/preview")
def preview_relation_source(
    relation_source_id: int,
    user: Any = Depends(require_permission("topology:build")),
) -> dict:
    """只读预览：实时取数并投影成关系边，不建构建记录、不写图。"""
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        current = GraphRelationSourceService().get_source(relation_source_id)
        _assert_datasource_visible(session, user, current["datasource_id"])
        return GraphRelationSourceService().preview(relation_source_id)

    return {"data": _run()}


@router.post("/relation-sources/{relation_source_id}/build")
def build_relation_source(
    relation_source_id: int,
    body: RelationBuildIn,
    user: AuthContext = Depends(require_permission("topology:build")),
) -> dict:
    """按关系来源一键构建；publish=true 还需 topology:publish 权限。"""
    if body.publish and "topology:publish" not in user.permission_codes:
        raise ApiError("AUTH-1403", details={"required": ["topology:publish"]})
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        current = GraphRelationSourceService().get_source(relation_source_id)
        _assert_datasource_visible(session, user, current["datasource_id"])
        return GraphRelationSourceService().build(
            relation_source_id, publish=body.publish, operator=_operator(user))

    return {"data": _run()}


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
    user: AuthContext = Depends(require_permission("topology:read")),
) -> dict:
    """拓扑浏览 Tab：指定/活动批次的节点与边（只读、上限 500；按数据范围裁剪）。"""
    from backend.shared.persistence.base import current_session, transactional

    @transactional()
    def _run() -> dict:
        session = current_session()
        data = TopologyService().read_graph(build_id, limit=limit)
        scope = AuthorizationService.explicit_resource_scope(session, user.user_id, "ASSET")
        if scope is not None:
            allowed = set(scope)
            nodes = [n for n in data.get("nodes") or []
                     if int(n.get("asset_id") or 0) in allowed]
            edges = [e for e in data.get("edges") or []
                     if int(e.get("from_asset_id") or 0) in allowed
                     and int(e.get("to_asset_id") or 0) in allowed]
            data = {**data, "nodes": nodes, "edges": edges,
                    "node_count": len(nodes), "edge_count": len(edges)}
        return data

    return {"data": _run()}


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


@router.get("/webhook-sources")
def list_graph_webhooks(
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """推送接入配置列表。"""

    @transactional()
    def _run() -> list:
        from backend.core.modules.topology.webhook import GraphWebhookService

        return GraphWebhookService.list_webhooks(current_session())

    return {"data": _run()}


class GraphWebhookCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=2, max_length=64)
    mapping: dict = Field(default_factory=dict)
    publish: bool = False


@router.post("/webhook-sources")
def create_graph_webhook(
    body: GraphWebhookCreateIn,
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """创建推送接入配置（返回令牌，仅此一次完整展示）。"""

    @transactional()
    def _run() -> dict:
        from backend.core.modules.topology.webhook import GraphWebhookService

        return GraphWebhookService.create_webhook(
            current_session(), name=body.name, code=body.code,
            mapping=body.mapping, publish=body.publish,
            operator=user.username)

    return {"data": _run()}


@router.delete("/webhook-sources/{webhook_source_id}")
def delete_graph_webhook(
    webhook_source_id: int,
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """删除推送接入配置（令牌随之失效）。"""

    @transactional()
    def _run() -> dict:
        from backend.core.modules.topology.webhook import GraphWebhookService

        GraphWebhookService.delete_webhook(
            current_session(), webhook_source_id, operator=user.username)
        return {"deleted": 1}

    return {"data": _run()}

@router.get("/webhook-sources/{webhook_source_id}/last-payload")
def get_webhook_last_payload(
    webhook_source_id: int,
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """最近一次推送的原始载荷（映射未配置时作为样例）。"""

    @transactional()
    def _run() -> Any:
        from backend.core.modules.topology.webhook import GraphWebhookService

        return GraphWebhookService.last_payload(current_session(), webhook_source_id)

    return {"data": _run()}


class GraphWebhookAiIn(BaseModel):
    sample: Any = Field(default=None)


@router.post("/webhook-sources/ai-mapping")
def suggest_webhook_mapping_ai(
    body: GraphWebhookAiIn,
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """LLM 分析样例数据 → 建议字段映射（人工确认后应用）。"""

    from backend.core.modules.topology.webhook import GraphWebhookService

    return {"data": GraphWebhookService.suggest_mapping(body.sample)}


class GraphWebhookMappingIn(BaseModel):
    mapping: dict = Field(default_factory=dict)


@router.put("/webhook-sources/{webhook_source_id}/mapping")
def update_webhook_mapping(
    webhook_source_id: int,
    body: GraphWebhookMappingIn,
    user: AuthContext = Depends(require_permission("topology:publish")),
) -> dict:
    """更新字段映射（配置完成后激活）。"""

    @transactional()
    def _run() -> dict:
        from backend.core.modules.topology.webhook import GraphWebhookService

        return GraphWebhookService.update_mapping(
            current_session(), webhook_source_id, body.mapping)

    return {"data": _run()}

