"""GraphAdapter：Neo4j 唯一通道（M1-AS-03；02 §8 接口协议）。

- driver：GraphDatabase.driver(bolt uri, auth) + verify_connectivity（惰性单例）；
- write_build：MERGE ON CREATE 写入带 build_id 的节点与关系（幂等重放安全）；
- query_path：有参模板 Cypher（禁任意 Cypher，方案 §12.3）；关系类型白名单，
  max_depth ≤ 3、返回节点上限 100，超限截断并标注 truncated: true（TOP-1003）；
- cleanup_build：只删 build_id 匹配的批次（build_id 不匹配即删，批次隔离）。

Neo4j 不可达 → TOP-1002；参数非法（关系类型不在白名单/深度超限）→ COMMON-0422。
"""

from __future__ import annotations

import logging
from typing import Any

from backend.settings import get_settings
from backend.shared.common.errors import ApiError

logger = logging.getLogger(__name__)

# 关系字典白名单（方案 §4.1；MANAGED_BY/LOCATED_IN 为属性列不建边）
RELATION_TYPES: tuple[str, ...] = (
    "DEPENDS_ON", "CALLS", "DEPLOYED_ON", "CONTAINS", "CONNECTS_TO",
)

# 节点标签白名单（首期六类，方案 §4.1；与 backend.core.modules.asset.models.ASSET_TYPES 一致）
NODE_LABELS: tuple[str, ...] = (
    "BusinessSystem", "Application", "Service",
    "Host", "DatabaseInstance", "Middleware",
)

QUERY_MAX_DEPTH = 3          # 查询模板深度上限（02 §8.4：max_depth≤3）
QUERY_MAX_NODES = 100        # 返回节点上限（截断标注 truncated:true）

_driver: Any = None


class GraphAdapter:
    """Neo4j 构建写入 / 有参查询 / 批次清理（02 §8 GraphAdapter 协议）。"""

    def __init__(self, uri: str | None = None, user: str | None = None,
                 password: str | None = None) -> None:
        cfg = get_settings()
        self._uri = uri or cfg.neo4j_uri
        self._user = user or cfg.neo4j_user
        self._password = password or cfg.neo4j_password
        if not self._uri or not self._password:
            raise ApiError("TOP-1002", details={"reason": "neo4j_not_configured"})

    # ------------------------------------------------------------ 连接
    def _driver(self) -> Any:
        global _driver
        if _driver is None:
            from neo4j import GraphDatabase

            _driver = GraphDatabase.driver(self._uri, auth=(self._user, self._password))
        try:
            _driver.verify_connectivity()
        except Exception as exc:  # noqa: BLE001
            raise ApiError("TOP-1002", details={"reason": str(exc)}) from exc
        return _driver

    # ------------------------------------------------------------ 构建写入
    def write_build(self, build_id: int, nodes: list[dict], edges: list[dict]) -> dict:
        """MERGE ON CREATE 写入节点与关系（均带 build_id 属性，02 §8.2）。

        nodes: [{asset_type, asset_id, name, environment, managed_by?, located_in?}]
          —— asset_id 为平台 asset_id（int）；节点键 (build_id, asset_id) 唯一。
        edges: [{rel_type, from_asset_id, to_asset_id}]
        返回 {node_count, edge_count}（实际写入计数）。
        """
        with self._driver().session() as session:  # type: ignore[union-attr]
            def _tx(tx: Any) -> dict:
                n = 0
                for node in nodes:
                    label = node["asset_type"]
                    if label not in NODE_LABELS:
                        raise ApiError("COMMON-0422", details={
                            "field": "asset_type", "reason": f"not_in_whitelist:{label}"})
                    tx.run(
                        "MERGE (a:%s {build_id: $build_id, asset_id: $asset_id}) "
                        "ON CREATE SET a.name = $name, a.environment = $environment, "
                        "a.managed_by = $managed_by, a.located_in = $located_in"
                        % label,
                        build_id=int(build_id), asset_id=int(node["asset_id"]),
                        name=node.get("name") or "",
                        environment=node.get("environment") or "default",
                        managed_by=node.get("managed_by"),
                        located_in=node.get("located_in"),
                    )
                    n += 1
                e = 0
                for edge in edges:
                    rel_type = edge["rel_type"]
                    if rel_type not in RELATION_TYPES:
                        raise ApiError("COMMON-0422", details={
                            "field": "rel_type", "reason": f"not_in_whitelist:{rel_type}"})
                    tx.run(
                        "MATCH (x {build_id: $build_id, asset_id: $from_id}) "
                        "MATCH (y {build_id: $build_id, asset_id: $to_id}) "
                        "MERGE (x)-[r:%s {build_id: $build_id}]->(y) "
                        "ON CREATE SET r.fault_propagate = $fault_propagate"
                        % rel_type,
                        build_id=int(build_id),
                        from_id=int(edge["from_asset_id"]), to_id=int(edge["to_asset_id"]),
                        fault_propagate=edge.get("fault_propagate", False),
                    )
                    e += 1
                return {"node_count": n, "edge_count": e}

            return session.execute_write(_tx)

    # ------------------------------------------------------------ 计数校验
    def count_build(self, build_id: int) -> dict:
        """批次节点/边计数（VALIDATING 阶段与输入比对，方案 §4.3 步骤 3）。"""
        with self._driver().session() as session:  # type: ignore[union-attr]
            nodes = session.run(
                "MATCH (n {build_id: $bid}) RETURN count(n) AS c", bid=int(build_id)
            ).single()["c"]
            edges = session.run(
                "MATCH ()-[r {build_id: $bid}]->() RETURN count(r) AS c", bid=int(build_id)
            ).single()["c"]
            return {"node_count": int(nodes), "edge_count": int(edges)}

    # ------------------------------------------------------------ 有参查询
    def query_path(
        self, start_asset_id: int, rel_type: str, direction: str, max_depth: int,
        *, build_id: int,
    ) -> dict:
        """预置有参模板（deps_reverse/impact_downstream 同通道；02 §8.4）。

        - rel_type 限白名单；direction ∈ out/in；max_depth ≤ 3（超限按 3 截断执行
          并在结果标注）；节点上限 100，超限 truncated: true（TOP-1003 语义）。
        """
        if rel_type not in RELATION_TYPES:
            raise ApiError("COMMON-0422", details={
                "field": "rel_type", "reason": f"not_in_whitelist:{rel_type}"})
        if direction not in ("out", "in"):
            raise ApiError("COMMON-0422", details={
                "field": "direction", "reason": f"must_be_out_or_in:{direction}"})
        depth = min(int(max_depth), QUERY_MAX_DEPTH)
        depth_limited = int(max_depth) > QUERY_MAX_DEPTH
        pattern = (
            "(start)-[:%s*1..%d]->()" % (rel_type, depth) if direction == "out"
            else "(start)<-[:%s*1..%d]-()" % (rel_type, depth)
        )
        cypher = (
            "MATCH (start {build_id: $bid, asset_id: $aid}) "
            "MATCH p = " + pattern + " "
            "WITH p LIMIT $max_paths "
            "WITH p, nodes(p) AS ns "
            "RETURN [n IN ns | {asset_id: n.asset_id, asset_type: labels(n)[0], "
            "name: n.name, environment: n.environment}] AS node_list, "
            "[rel IN relationships(p) | type(rel)] AS rel_types"
        )
        with self._driver().session() as session:  # type: ignore[union-attr]
            rows = session.run(
                cypher, bid=int(build_id), aid=int(start_asset_id),
                max_paths=QUERY_MAX_NODES + 1,
            ).data()
        truncated = False
        paths: list[dict] = []
        seen_nodes: set[int] = set()
        for row in rows:
            if len(seen_nodes) >= QUERY_MAX_NODES:
                truncated = True
                break
            for node in row["node_list"]:
                if node.get("asset_id") is not None:
                    seen_nodes.add(int(node["asset_id"]))
            paths.append({
                "nodes": row["node_list"][:QUERY_MAX_NODES],
                "rel_types": row["rel_types"],
            })
        if len(rows) > len(paths):
            truncated = True
        return {
            "build_id": int(build_id),
            "start_asset_id": int(start_asset_id),
            "rel_type": rel_type, "direction": direction, "max_depth": depth,
            "paths": paths,
            "node_count": len(seen_nodes),
            "truncated": truncated or depth_limited,
            "coverage_note": (
                "查询深度被限制为 %d 或节点数超过 %d，结果已截断" % (depth, QUERY_MAX_NODES)
            ) if (truncated or depth_limited) else None,
        }

    # ------------------------------------------------------------ 批次清理
    def cleanup_build(self, build_id: int) -> dict:
        """清理指定 build_id 批次（build_id 不匹配即删；06 §13.1 批次带 build_id 可清理）。"""
        with self._driver().session() as session:  # type: ignore[union-attr]
            nodes = session.run(
                "MATCH (n {build_id: $bid}) DETACH DELETE n RETURN count(n) AS c",
                bid=int(build_id),
            ).single()["c"]
            return {"build_id": int(build_id), "deleted_nodes": int(nodes)}


def reset_driver_singleton() -> None:
    """测试钩子：清空进程级 driver 单例（切换 Neo4j 目标后调用）。"""
    global _driver
    if _driver is not None:
        try:
            _driver.close()
        except Exception:  # noqa: BLE001
            pass
    _driver = None
