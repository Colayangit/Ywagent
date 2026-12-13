"""角色资源授权，支持与功能权限在同一事务内保存。"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import bindparam, text

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.shared.common.errors import ApiError
from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/service-authorizations", tags=["authorization"])

DIMENSIONS: list[dict[str, Any]] = [
    {"grant_dim": kind, "resource_type": kind, "label": label, "enforced": True,
     "note": note}
    for kind, label, note in (
        ("DATASOURCE", "数据源", "智能体查询的数据源，未授权时不可查询"),
        ("ASSET", "数据范围", "按事件、指标、风险记录和活动图谱中的对象 ID 限制可见范围"),
    )
] + [
    {"grant_dim": "DATA", "resource_type": "KNOWLEDGE_SET", "label": "知识集",
     "enforced": True, "note": "检索按用户有效知识集裁剪（resource_grant）"},
    {"grant_dim": "TOOL", "resource_type": "TOOL_SET", "label": "工具集",
     "enforced": True,
     "note": "调用时同时校验工具权限码和工具集"},
    {"grant_dim": "ASSISTANT", "resource_type": "ASSISTANT", "label": "智能体",
     "enforced": True,
     "note": "对话时校验活动发布和角色授权"},
]


class SubjectGrantsIn(BaseModel):
    """主体服务授权的全量替换请求。

    数组省略（None）→ 该维度保持原授权（含历史通配行）；传 [] → 清空该维度；字符串 "*" 包含未来新增资源。
    codes 省略 → 功能权限保持不变。全部省略时只做一次读取，不写库。
    """

    knowledge_set_ids: list[int] | Literal["*"] | None = None
    tool_set_ids: list[int] | Literal["*"] | None = None
    assistant_ids: list[int] | Literal["*"] | None = None
    datasource_ids: list[int] | Literal["*"] | None = None
    asset_ids: list[int] | Literal["*"] | None = None
    codes: list[str] | None = None
    expected_revision: int | None = None


def _operator(user: AuthContext) -> str:
    return user.username or "api"


def _authorization():
    from backend.core.modules.authorization.service import AuthorizationService

    return AuthorizationService


def _subject(subject_type: str, subject_id: int) -> tuple[str, int]:
    st = str(subject_type or "").upper()
    if st != "ROLE":
        raise ApiError("COMMON-0422", details={
            "field": "subject_type", "allowed": ["ROLE"]})
    return st, int(subject_id)


def _sources(session: Any) -> list[dict]:
    return [dict(row) for row in session.execute(text(
        "SELECT datasource_id, name, status FROM public.datasource WHERE type='TABLE' ORDER BY name"
    )).mappings()]


def _assets(session: Any, ids: list[int] | None = None) -> dict:
    """按需读取目录，保存时仅检查新增 ID。浏览器一律接收十进制字符串。"""
    from backend.core.modules.topology.service import TopologyService

    labels = {}
    for source in ("alert_episode", "metric_sample", "risk_forecast"):
        label = "max(asset_external_key)" if source == "alert_episode" else "NULL"
        sql = f"SELECT asset_id, {label} FROM public.{source} WHERE asset_id > 0"
        if ids is not None:
            sql += " AND asset_id IN :ids"
        query = text(sql + " GROUP BY asset_id")
        if ids is not None:
            query = query.bindparams(bindparam("ids", value=ids, expanding=True))
        for key, name in session.execute(query):
            labels.setdefault(int(key), name)
    missing = [key for key in ids if key not in labels] if ids is not None else None
    warning = None
    if missing is None or missing:
        try:
            graph = TopologyService().active_asset_labels(missing)
        except Exception:
            if ids is not None:
                raise ApiError("COMMON-0503", details={"reason": "asset_directory_unavailable"}) from None
            warning = "图谱目录暂时不可用，已保留现有授权。"
        else:
            for key, name in graph.items():
                labels[key] = name or labels.get(key)
    return {"assets": [{"asset_id": str(key), "name": labels[key] or f"对象 {key}"}
                       for key in sorted(labels)], "warning": warning}


@router.get("/assets")
def asset_directory(user: AuthContext = Depends(require_permission("authorization:manage"))) -> dict:
    """按需装载数据范围对象，包含当前发布图谱。"""
    from backend.shared.persistence.base import current_session

    @transactional()
    def _run() -> dict:
        return _assets(current_session())

    return {"data": _run()}


@router.get("/catalog")
def service_authorization_catalog(
    user: AuthContext = Depends(require_permission("authorization:manage")),
    include_assets: bool = True,
) -> dict:
    """主体与资源目录（角色、知识集、工具集、智能体、数据源、数据范围、维度说明）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        from backend.core.modules.assistant.service import AssistantService
        from backend.core.modules.knowledge.service import KnowledgeService

        session = current_session()
        authz = _authorization()
        roles = authz().list_roles()
        knowledge_sets = KnowledgeService().list_knowledge_sets(
            session, include_disabled=True)
        tool_sets = AssistantService().list_tool_sets()
        assistants = AssistantService().list_configs()
        return {
            "subjects": {
                "users": [],
                "roles": [{
                    "role_id": int(r["role_id"]), "code": r["code"],
                    "name": r["name"], "status": r["status"],
                } for r in roles],
            },
            "resources": {
                "datasources": _sources(session), "assets": _assets(session)["assets"] if include_assets else [],
                "knowledge_sets": [{
                    "ks_id": int(k["ks_id"]), "name": k["name"],
                    "status": k["status"], "category": k.get("category"),
                    "category_id": k.get("category_id"),
                } for k in knowledge_sets],
                "tool_sets": [{
                    "tool_set_id": int(t["tool_set_id"]), "name": t["name"],
                    "status": t["status"], "tools": list(t.get("tools") or []),
                } for t in tool_sets],
                "assistants": [{
                    "config_id": int(c["config_id"]), "name": c["name"],
                    "status": c["status"],
                } for c in assistants],
            },
            "dimensions": DIMENSIONS,
        }

    return {"data": _run()}


@router.get("")
def list_service_authorizations(
    subject_type: str | None = None,
    user: AuthContext = Depends(require_permission("authorization:manage")),
) -> dict:
    """有 ACTIVE 服务授权的主体汇总（矩阵左栏）。"""

    @transactional()
    def _run() -> list:
        from backend.shared.persistence.base import current_session

        session = current_session()
        authz = _authorization()
        if subject_type:
            _subject(subject_type, 0)
        rows = [row for row in authz.list_grant_subjects(session) if row["subject_type"] == "ROLE"]
        labels = authz.subject_labels(session, "ROLE", [row["subject_id"] for row in rows])
        for row in rows:
            row["subject_name"] = labels.get(row["subject_id"], f"#{row['subject_id']}")
        return rows

    return {"data": _run()}


def _build_detail(session: Any, subject_type: str, subject_id: int) -> dict:
    """主体当前授权（按资源类型分组，通配单列）。"""
    from backend.core.modules.assistant.service import AssistantService
    from backend.core.modules.knowledge.service import KnowledgeService

    authz = _authorization()
    grants = authz.list_grants(
        session, subject_type=subject_type, subject_id=subject_id,
        status="ACTIVE", page=1, page_size=None)["items"]
    wildcard = {g["resource_type"] for g in grants if g["resource_id"] is None}

    ks_ids: set[int] = set()
    tool_ids: set[int] = set()
    assistant_ids: set[int] = set()
    for g in grants:
        rid = g["resource_id"]
        if rid is None:
            continue
        if g["resource_type"] == "KNOWLEDGE_SET":
            ks_ids.add(int(rid))
        elif g["resource_type"] == "TOOL_SET":
            tool_ids.add(int(rid))
        elif g["resource_type"] == "ASSISTANT":
            assistant_ids.add(int(rid))

    ks_map = {int(k["ks_id"]): k for k in KnowledgeService().list_knowledge_sets(
        session, include_disabled=True)}
    tool_map = {int(t["tool_set_id"]): t for t in AssistantService().list_tool_sets()}
    assistant_map = {int(c["config_id"]): c for c in AssistantService().list_configs()}
    labels = authz.subject_labels(session, subject_type, [subject_id])

    if "KNOWLEDGE_SET" in wildcard:
        ks_ids.update(key for key, item in ks_map.items() if item["status"] == "ACTIVE")
    if "TOOL_SET" in wildcard:
        tool_ids.update(key for key, item in tool_map.items() if item["status"] == "ACTIVE")
    if "ASSISTANT" in wildcard:
        assistant_ids.update(assistant_map)
    knowledge_sets: list[dict[str, Any]] = []
    for ks_id in sorted(ks_ids):
        item = ks_map.get(ks_id)
        if item is not None:
            knowledge_sets.append({
                "ks_id": ks_id, "name": item["name"], "status": item["status"],
                "category": item.get("category"), "category_id": item.get("category_id")})
    tool_sets: list[dict[str, Any]] = []
    for tool_id in sorted(tool_ids):
        item = tool_map.get(tool_id)
        if item is not None:
            tool_sets.append({
                "tool_set_id": tool_id, "name": item["name"],
                "status": item["status"]})
    assistants: list[dict[str, Any]] = []
    for config_id in sorted(assistant_ids):
        item = assistant_map.get(config_id)
        if item is not None:
            assistants.append({
                "config_id": config_id, "name": item["name"],
                "status": item["status"]})

    return {
        "subject_type": subject_type, "subject_id": subject_id,
        "subject_name": labels.get(subject_id, f"#{subject_id}"),
        "datasource_ids": sorted({int(g["resource_id"]) for g in grants
                                  if g["resource_type"] == "DATASOURCE" and g["resource_id"]}),
        "asset_ids": sorted({str(g["resource_id"]) for g in grants
                             if g["resource_type"] == "ASSET" and g["resource_id"]}),
        "knowledge_sets": knowledge_sets,
        "tool_sets": tool_sets,
        "assistants": assistants,
        "grant_count": len(grants), "wildcard_types": sorted(wildcard),
    }


@router.get("/{subject_type}/{subject_id}")
def get_service_authorization(
    subject_type: str,
    subject_id: int,
    user: AuthContext = Depends(require_permission("authorization:manage")),
) -> dict:
    """某主体当前服务授权（知识集/工具集/智能体/数据源/数据范围）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        st, sid = _subject(subject_type, subject_id)
        return _build_detail(session, st, sid)

    return {"data": _run()}


@router.put("/{subject_type}/{subject_id}")
def put_service_authorization(
    subject_type: str,
    subject_id: int,
    body: SubjectGrantsIn,
    user: AuthContext = Depends(require_permission("authorization:manage")),
) -> dict:
    """保存角色授权：传入的维度全量替换，未传维度保持不变；功能权限可选同事务提交。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        from backend.core.modules.assistant.service import AssistantService
        from backend.core.modules.knowledge.service import KnowledgeService

        session = current_session()
        authz = _authorization()
        st, sid = _subject(subject_type, subject_id)

        authz.lock_role(session, sid, body.expected_revision)

        def _ids(values: list[int] | Literal["*"] | None) -> list[int]:
            if values is None or values == "*":
                return []
            if any(not 0 < int(v) < 2**63 for v in values):
                raise ApiError("COMMON-0422", details={"field": "resource_id"})
            return sorted({int(v) for v in values if int(v) > 0})

        ks_ids = _ids(body.knowledge_set_ids)
        tool_ids = _ids(body.tool_set_ids)
        assistant_ids = _ids(body.assistant_ids)

        ks_map = {int(k["ks_id"]): k for k in KnowledgeService().list_knowledge_sets(
            session, include_disabled=True)}
        tool_map = {int(t["tool_set_id"]): t for t in AssistantService().list_tool_sets()}
        assistant_map = {int(c["config_id"]): c for c in AssistantService().list_configs()}

        previous = authz.list_grants(
            session, subject_type=st, subject_id=sid, page_size=None)["items"]
        existing = {(row["resource_type"], row["resource_id"]) for row in previous}
        if body.knowledge_set_ids is not None:
            for ks in ks_ids:
                item = ks_map.get(ks)
                if item is None:
                    raise ApiError("COMMON-0404", details={
                        "resource": "knowledge_set", "ks_id": ks})
                if item["status"] != "ACTIVE" and ("KNOWLEDGE_SET", ks) not in existing:
                    raise ApiError("COMMON-0422", details={
                        "field": "knowledge_set_ids", "reason": "not_active", "ks_id": ks})
        if body.tool_set_ids is not None:
            for tid in tool_ids:
                item = tool_map.get(tid)
                if item is None:
                    raise ApiError("COMMON-0404", details={
                        "resource": "tool_set", "tool_set_id": tid})
                if item["status"] != "ACTIVE" and ("TOOL_SET", tid) not in existing:
                    raise ApiError("COMMON-0422", details={
                        "field": "tool_set_ids", "reason": "not_active", "tool_set_id": tid})
        if body.assistant_ids is not None:
            for cid in assistant_ids:
                if cid not in assistant_map:
                    raise ApiError("COMMON-0404", details={
                        "resource": "assistant_config", "config_id": cid})

        entries: list[dict[str, Any]] = []
        managed: set[str] = set()
        for dim, kind, values, selected in (
            ("DATA", "KNOWLEDGE_SET", body.knowledge_set_ids, ks_ids),
            ("TOOL", "TOOL_SET", body.tool_set_ids, tool_ids),
            ("ASSISTANT", "ASSISTANT", body.assistant_ids, assistant_ids),
        ):
            if values is not None:
                managed.add(dim)
                entries.extend({"grant_dim": dim, "resource_type": kind, "resource_id": rid}
                               for rid in (["*"] if values == "*" else selected))

        for kind, values in (("DATASOURCE", body.datasource_ids), ("ASSET", body.asset_ids)):
            if values is None:
                continue
            managed.add(kind)
            if values == "*":
                entries.append({"grant_dim": kind, "resource_type": kind, "resource_id": "*"})
                continue
            ids = _ids(values)
            added = [rid for rid in ids if (kind, rid) not in existing]
            allowed: set[int] = set()
            if added and kind == "DATASOURCE":
                allowed = {int(row["datasource_id"]) for row in _sources(session) if row["status"] == "ACTIVE"}
            elif added:
                allowed = {int(row["asset_id"]) for row in _assets(session, added)["assets"]}
            for rid in ids:
                if rid not in allowed and (kind, rid) not in existing:
                    raise ApiError("COMMON-0422", details={"resource_type": kind, "reason": "not_available"})
                entries.append({"grant_dim": kind, "resource_type": kind, "resource_id": rid})

        if not managed and body.codes is None:
            return {"subject_type": st, "subject_id": sid, "added": 0, "revoked": 0,
                    "kept": 0, "changed": False,
                    "authorization": _build_detail(session, st, sid)}

        if body.codes is not None and set(body.codes) != set(authz().role_permissions(sid)):
            authz().set_role_permissions(sid, body.codes, operator=_operator(user))
        if managed:
            result = authz.apply_grants(
                session, st, sid, entries, dims=managed, operator=_operator(user))
        else:
            result = {"subject_type": st, "subject_id": sid, "added": 0,
                      "revoked": 0, "kept": 0, "changed": False}
        return {**result, "authorization": _build_detail(session, st, sid)}

    return {"data": _run()}


@router.delete("/{subject_type}/{subject_id}/grants/{grant_id}")
def revoke_service_authorization(
    subject_type: str,
    subject_id: int,
    grant_id: int,
    user: AuthContext = Depends(require_permission("authorization:manage")),
) -> dict:
    """撤销单条授权（status=REVOKED + perm_version 递增 + 审计）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        st, sid = _subject(subject_type, subject_id)
        grant = next(
            (g for g in _authorization().list_grants(
                session, subject_type=st, subject_id=sid,
                status="ACTIVE", page=1, page_size=None)["items"]
             if g["grant_id"] == int(grant_id)),
            None,
        )
        if grant is None:
            raise ApiError("COMMON-0404", details={"grant_id": grant_id})
        _authorization()().revoke_grant(int(grant_id), operator=_operator(user))
        return {"grant_id": int(grant_id), "status": "REVOKED"}

    return {"data": _run()}
