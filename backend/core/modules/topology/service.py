"""topology 域 Service（M1-AS-02；06 §9.4、04 §7、方案 §4.3 七步、02 §8.3）。

import_assets_yaml 全流程（同事务 + Neo4j 批次写）：
1. YAML 解析与校验（asset_type 首期六类、关系白名单 DEPENDS_ON/CALLS/
   DEPLOYED_ON/CONTAINS/CONNECTS_TO、端点存在性）；
2. 业务库建 graph_build(BUILDING) 记录（分配 build_id）；
3. 资产登记（复用 asset.service；已存在按唯一键复用）；
4. Neo4j 写入带 build_id 的节点与关系（GraphAdapter，MERGE ON CREATE）；
5. 状态机 BUILDING → VALIDATING，计数校验（节点/边 vs 输入）；
6. 校验通过 → READY；失败 → FAILED + cleanup_build（未清干净置 orphan_flag）；
7. publish=True：release_record(GRAPH, object_ref=build_id) 经 ReleaseService.activate
   发布（READY→PUBLISHED + 指针切换 + 激活历史，同事务）→ active_build_id 可查。

状态机守卫见 BUILD_TRANSITIONS；非法迁移 → TOP-1004。
Router 只做参数校验与调用本类（AGENTS.md 原则 6）。
"""

from __future__ import annotations

import logging
from typing import Any

import yaml as pyyaml
from sqlalchemy import select

from backend.core.engines.graph.engine import (
    NODE_LABELS,
    RELATION_TYPES,
    GraphEngine,
)
from backend.core.modules.asset.service import AssetService
from backend.core.modules.audit.service import record
from backend.core.modules.release.service import ReleaseService
from backend.core.modules.topology.models import GraphBuild
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence.base import current_session, transactional
from backend.shared.persistence.biz_no import next_biz_no

logger = logging.getLogger(__name__)

ST_BUILDING = "BUILDING"
ST_VALIDATING = "VALIDATING"
ST_READY = "READY"
ST_FAILED = "FAILED"
ST_ABORTED = "ABORTED"
ST_PURGING = "PURGING"
ST_PURGED = "PURGED"

# 04 §7 状态机迁移表（M1 只走 BUILDING→VALIDATING→READY+激活；ABORTED/清理在 M3，
# 迁移表完整登记供守卫拒绝非法迁移）
BUILD_TRANSITIONS: dict[str, set[str]] = {
    ST_BUILDING: {ST_VALIDATING, ST_ABORTED, ST_FAILED},
    ST_VALIDATING: {ST_READY, ST_FAILED},
    ST_READY: {ST_ABORTED, ST_PURGING},
    ST_FAILED: set(),
    ST_ABORTED: set(),
    ST_PURGING: {ST_PURGED},
    ST_PURGED: set(),
}

EVT_BUILD_READY = "graph_build_ready"
EVT_BUILD_FAILED = "graph_build_failed"


def _current() -> Any:
    session = current_session()
    if session is None:
        raise RuntimeError("TopologyService 需在 @transactional 上下文中调用")
    return session


class TopologyService:
    """图谱导入/构建/发布 Service。"""

    # ------------------------------------------------------------ 状态机
    @transactional()
    def transition_build(self, build_id: int, to_status: str, *,
                         operator: str = "system",
                         validate_report: dict | None = None) -> dict:
        """graph_build 状态迁移（04 §7 迁移表守卫；非法迁移 → TOP-1004）。"""
        session = _current()
        build = self._build_or_404(session, int(build_id))
        if to_status not in BUILD_TRANSITIONS.get(build.status, set()):
            raise ApiError("TOP-1004", details={
                "reason": "illegal_transition",
                "from": build.status, "to": to_status,
                "build_id": int(build_id)})
        build.status = to_status
        build.updated_at = utcnow()
        build.updated_by = operator
        if validate_report is not None:
            build.validate_report_json = validate_report
        return self._view(build)

    # ------------------------------------------------------------ YAML 导入
    @transactional()
    def import_assets_yaml(self, yaml_text: str, *, publish: bool = False,
                           operator: str = "system") -> dict:
        """YAML 导入 → 构建 → 校验 → READY（publish=True 时同事务发布）。"""
        session = _current()
        doc = self._parse_yaml(yaml_text)
        assets_spec = doc.get("assets") or []
        relations_spec = doc.get("relations") or []
        if not isinstance(assets_spec, list) or not assets_spec:
            raise ApiError("COMMON-0422", details={"field": "assets",
                                                   "reason": "empty_or_missing"})
        if not isinstance(relations_spec, list):
            raise ApiError("COMMON-0422", details={"field": "relations"})

        # 步骤 1：校验（类型枚举 + 关系白名单 + 端点存在性）
        keys: set[tuple[str, str]] = set()
        for item in assets_spec:
            self._validate_asset_spec(item, keys)
        for rel in relations_spec:
            self._validate_relation_spec(rel, keys)

        # 步骤 2：业务库建 BUILDING 记录（分配 build_id）
        biz_no = next_biz_no(session, "BLD")
        build = GraphBuild(
            public_id=new_public_id(), biz_no=biz_no,
            status=ST_BUILDING, source_snapshot_id=None,
            created_by=operator, updated_by=operator,
        )
        session.add(build)
        session.flush()
        build_id = int(build.build_id)

        # 步骤 3：资产登记（已存在复用；否则经 AssetService 公开接口登记）
        asset_service = AssetService()
        key_to_asset: dict[tuple[str, str], dict] = {}
        for item in assets_spec:
            key = (str(item["external_key"]), str(item.get("environment") or "default"))
            existing = asset_service.find_asset(
                str(item["source_type"]), key[0], environment=key[1])
            if existing is not None:
                view = existing
            else:
                view = asset_service.register_asset(
                    str(item["asset_type"]), str(item["name"]),
                    str(item["source_type"]), str(item["external_key"]),
                    environment=key[1], business=item.get("business"),
                    managed_by=item.get("managed_by"),
                    located_in=item.get("located_in"),
                    aliases=item.get("aliases"), build_id=build_id,
                    operator=operator,
                )
            key_to_asset[key] = view

        # 步骤 4：Neo4j 写入带 build_id 的批次
        engine = GraphEngine()
        nodes = []
        for spec in assets_spec:
            view = key_to_asset[(str(spec["external_key"]),
                                 str(spec.get("environment") or "default"))]
            nodes.append({
                "asset_type": view["asset_type"],
                "asset_id": int(view["asset_id"]),
                "name": str(spec["name"]),
                "environment": str(spec.get("environment") or "default"),
                "managed_by": spec.get("managed_by"),
                "located_in": spec.get("located_in"),
            })
        edges = [{
            "rel_type": str(rel["type"]),
            "from_asset_id": key_to_asset[
                (str(rel["from"]), str(rel.get("environment") or "default"))]["asset_id"],
            "to_asset_id": key_to_asset[
                (str(rel["to"]), str(rel.get("environment") or "default"))]["asset_id"],
            "fault_propagate": bool(rel.get("fault_propagate", False)),
        } for rel in relations_spec]
        try:
            engine.write_build(build_id, nodes, edges)
        except ApiError:
            self._fail_build(session, build, operator, "neo4j_write_failed")
            raise

        # 步骤 5：BUILDING → VALIDATING + 计数校验
        self._guarded_transition(build, ST_VALIDATING, operator,
                                 {"node_count": len(nodes), "edge_count": len(edges)})
        report = engine.validate(build_id, {"node_count": len(nodes),
                                            "edge_count": len(edges)})
        if not report["passed"]:
            self._fail_build(session, build, operator, "count_mismatch", report)
            raise ApiError("COMMON-0422", details={
                "reason": "graph_validate_failed", "report": report,
                "build_id": build_id})
        self._guarded_transition(build, ST_READY, operator, report)
        build.node_count = int(report["actual"]["node_count"])
        build.edge_count = int(report["actual"]["edge_count"])
        record(
            session,
            event_code=EVT_BUILD_READY,
            subject_type="GRAPH_BUILD",
            subject_id=build.public_id,
            object_type="graph_build",
            object_id=str(build_id),
            detail={"node_count": build.node_count, "edge_count": build.edge_count},
            created_by=operator,
        )

        result: dict = self._view(build)

        # 步骤 7：显式发布（READY → release.activate 同事务）
        if publish:
            release_service = ReleaseService()
            created = release_service.create_release(
                "GRAPH", str(build_id),
                {"build_id": build_id, "node_count": build.node_count,
                 "edge_count": build.edge_count, "biz_no": build.biz_no},
                operator=operator, biz_no=build.biz_no,
            )
            activated = release_service.activate(
                "GRAPH", str(build_id), int(created["release_id"]), operator=operator)
            result["release_id"] = int(created["release_id"])
            result["release_public_id"] = created["public_id"]
            result["release_version"] = int(created["version"])
            result["published_at"] = activated.get("activated_at")
        return result

    # ------------------------------------------------------------ 活动指针
    @transactional()
    def active_topology(self) -> dict:
        """GET /topology/active：active_build_id 与统计（无活动版本返回 null）。

        GRAPH 活动指针以 object_ref=build_id 存在；取最新激活的 GRAPH 指针。
        """
        session = _current()
        release_service = ReleaseService()
        pointer = release_service.latest_pointer("GRAPH")
        if pointer is None:
            return {"active_build_id": None, "release_id": None,
                    "node_count": None, "edge_count": None}
        release = release_service.get_release(int(pointer["release_id"]))
        build = self._build_or_404(session, int(release["object_ref"]))
        return {
            "active_build_id": int(build.build_id),
            "build_public_id": build.public_id,
            "release_id": int(pointer["release_id"]),
            "release_version": release["version"],
            "status": build.status,
            "node_count": int(build.node_count),
            "edge_count": int(build.edge_count),
            "activated_at": pointer["activated_at"],
        }

    # ------------------------------------------------------------ 内部
    @staticmethod
    def _parse_yaml(yaml_text: str) -> dict:
        try:
            doc = pyyaml.safe_load(yaml_text)
        except pyyaml.YAMLError as exc:
            raise ApiError("COMMON-0422", details={
                "reason": "yaml_parse_failed", "error": str(exc)}) from exc
        if not isinstance(doc, dict):
            raise ApiError("COMMON-0422", details={"reason": "yaml_root_not_object"})
        return doc

    @staticmethod
    def _validate_asset_spec(item: Any, keys: set[tuple[str, str]]) -> None:
        if not isinstance(item, dict):
            raise ApiError("COMMON-0422", details={"field": "assets",
                                                   "reason": "item_not_object"})
        for field in ("asset_type", "name", "source_type", "external_key"):
            if not item.get(field):
                raise ApiError("COMMON-0422", details={
                    "field": field, "reason": "missing"})
        if str(item["asset_type"]) not in NODE_LABELS:
            raise ApiError("COMMON-0422", details={
                "field": "asset_type", "reason": f"not_in_first_six:{item['asset_type']}"})
        key = (str(item["external_key"]), str(item.get("environment") or "default"))
        if key in keys:
            raise ApiError("COMMON-0422", details={
                "reason": "duplicate_external_key", "key": key[0]})
        keys.add(key)

    @staticmethod
    def _validate_relation_spec(rel: Any, keys: set[tuple[str, str]]) -> None:
        if not isinstance(rel, dict):
            raise ApiError("COMMON-0422", details={"field": "relations",
                                                   "reason": "item_not_object"})
        if str(rel.get("type") or "") not in RELATION_TYPES:
            raise ApiError("COMMON-0422", details={
                "field": "type", "reason": f"not_in_whitelist:{rel.get('type')}",
                "whitelist": list(RELATION_TYPES)})
        env = str(rel.get("environment") or "default")
        for side in ("from", "to"):
            key = (str(rel.get(side) or ""), env)
            if key not in keys:
                raise ApiError("COMMON-0422", details={
                    "reason": f"unknown_endpoint:{side}", "external_key": key[0]})

    @staticmethod
    def _guarded_transition(build: GraphBuild, to_status: str, operator: str,
                            validate_report: dict | None = None) -> None:
        if to_status not in BUILD_TRANSITIONS.get(build.status, set()):
            raise ApiError("TOP-1004", details={
                "reason": "illegal_transition", "from": build.status, "to": to_status})
        build.status = to_status
        build.updated_at = utcnow()
        build.updated_by = operator
        if validate_report is not None:
            build.validate_report_json = validate_report

    def _fail_build(self, session: Any, build: GraphBuild, operator: str,
                    reason: str, report: dict | None = None) -> None:
        """校验失败/写失败 → FAILED + cleanup_build；未清干净置 orphan_flag。"""
        engine = GraphEngine()
        cleanup: dict = {}
        try:
            cleanup = engine.cleanup_build(int(build.build_id))
            build.orphan_flag = bool(cleanup.get("deleted_nodes", 0) > 0)
        except ApiError:
            build.orphan_flag = True  # 清理未完成 → 对账任务处理（04 §7）
        if build.status == ST_BUILDING:
            build.status = ST_FAILED
        elif ST_FAILED in BUILD_TRANSITIONS.get(build.status, set()):
            build.status = ST_FAILED
        build.updated_at = utcnow()
        build.updated_by = operator
        build.validate_report_json = {"failed": True, "reason": reason,
                                      "cleanup": cleanup, **(report or {})}
        record(
            session,
            event_code=EVT_BUILD_FAILED,
            subject_type="GRAPH_BUILD",
            subject_id=build.public_id,
            object_type="graph_build",
            object_id=str(build.build_id),
            detail={"reason": reason, "orphan_flag": build.orphan_flag},
            created_by=operator,
        )
        session.flush()

    @staticmethod
    def _build_or_404(session: Any, build_id: int) -> GraphBuild:
        build = session.get(GraphBuild, int(build_id))
        if build is None:
            raise ApiError("COMMON-0404", details={"build_id": int(build_id)})
        return build

    @staticmethod
    def _view(build: GraphBuild) -> dict:
        return {
            "build_id": int(build.build_id), "public_id": build.public_id,
            "biz_no": build.biz_no, "status": build.status,
            "node_count": int(build.node_count),
            "edge_count": int(build.edge_count),
            "orphan_flag": bool(build.orphan_flag),
            "validate_report_json": build.validate_report_json,
        }
