"""business/authorization Service（M0-ID-04/AU，03 §20）。

- resolve_permissions：权威解析（会话吊销 AUTH-1003 校验 + 角色权限码 + perm_version）。
- perm_version 传播（06 §3.5）：resource_grant / sys_user_role / sys_role_permission /
  组织变更写操作同事务递增受影响用户 perm_version，提交后 perm_cache.invalidate 广播。
- set_role_permissions / grant / revoke_grant：security-critical，审计同事务。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import bindparam, delete, func, select, text

from backend.core.modules.audit.service import record
from backend.core.modules.authorization.models import (
    ResourceGrant,
    SysRole,
    SysRolePermission,
    SysUserRef,
    SysUserRole,
)
from backend.shared.common.errors import ApiError
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence import transactional
from backend.shared.persistence.base import current_session
from backend.shared.security import perm_cache

if TYPE_CHECKING:
    from backend.shared.contracts import contracts

EVT_GRANT_CHANGED = "authz_grant_changed"
EVT_SERVICE_GRANT_CHANGED = "authz_service_grant_changed"

# 服务授权（四维授权中的数据/工具/智能体面）允许的组合；FUNCTION 走角色权限码。
SERVICE_GRANT_TYPES: tuple[tuple[str, str], ...] = (
    ("DATASOURCE", "DATASOURCE"),
    ("ASSET", "ASSET"),
    ("DATA", "KNOWLEDGE_SET"),
    ("TOOL", "TOOL_SET"),
    ("ASSISTANT", "ASSISTANT"),
)
GRANT_DIMS = ("FUNCTION", *(dim for dim, _ in SERVICE_GRANT_TYPES))
EVT_ROLE_PERM_CHANGED = "authz_role_perm_changed"
EVT_USER_ROLE_CHANGED = "authz_user_role_changed"
EVT_ROLE_CHANGED = "authz_role_changed"


class AuthorizationService:
    """授权与 AuthContext 计算（03 §20 AuthorizationService 进程内实现）。"""

    # ---- perm_version 传播（同事务） ----------------------------------------

    @staticmethod
    def bump_perm_version(session: Any, user_ids: list[int]) -> None:
        """同事务递增用户 perm_version 并失效进程内缓存（06 §3.5）。"""
        user_ids = sorted({int(u) for u in user_ids})
        if not user_ids:
            return
        from sqlalchemy import update

        session.execute(
            update(SysUserRef)
            .where(SysUserRef.sys_user_id.in_(user_ids))
            .values(perm_version=SysUserRef.perm_version + 1)
        )
        for uid in user_ids:
            perm_cache.invalidate(uid)

    @staticmethod
    def _affected_user_ids(session: Any, subject_type: str, subject_id: int) -> list[int]:
        """受影响主体 → 具体用户清单（USER 直取；ROLE → 全部成员，06 §3.5）。"""
        if subject_type == "USER":
            return [int(subject_id)]
        if subject_type == "ROLE":
            rows = session.execute(
                select(SysUserRole.user_id).where(SysUserRole.role_id == int(subject_id))
            ).all()
            return [int(r[0]) for r in rows]
        # APP/SERVICE：sys_api_key 表 M1 落地后补充传播（TODO M1）
        return []

    # ---- 权威解析（deny-only 缓存的唯一数据源） ------------------------------

    @transactional("REQUIRED")
    def resolve_snapshot(
        self, claims: dict[str, Any], check_session: bool = True
    ) -> perm_cache.PermSnapshot:
        """claims → 权威权限快照（deps.require_permission 的注入 resolver）。

        check_session=False 用于按 user_id 直查（管理员视角/resolve_permissions）。
        """
        session = current_session()
        assert session is not None
        if check_session:
            jti = str(claims.get("jti", ""))
            if not jti:
                raise ApiError("AUTH-1002")
            # 会话吊销权威校验（sys_session 属 identity 域，避免跨模块模型 import 走原生 SQL）
            row = session.execute(
                text(
                    "SELECT revoked_at, expires_at FROM public.sys_session WHERE token_jti = :jti"
                ),
                {"jti": jti},
            ).first()
            if row is None:
                raise ApiError("AUTH-1003")
            revoked_at, expires_at = row
            if revoked_at is not None:
                raise ApiError("AUTH-1003")
            if expires_at is not None and expires_at < utcnow():
                raise ApiError("AUTH-1002")

        user_id = int(claims["user_id"])
        user = session.get(SysUserRef, user_id)
        if user is None:
            raise ApiError("AUTH-1002")
        if user.status in ("LOCKED", "DISABLED"):
            raise ApiError("AUTH-1003")

        roles: list[str] = []
        codes: set[str] = set()
        role_rows = session.execute(
            select(SysRole.role_id, SysRole.code)
            .join(SysUserRole, SysUserRole.role_id == SysRole.role_id)
            .where(SysUserRole.user_id == user_id, SysRole.status == "ACTIVE")
        ).all()
        role_ids = []
        for role_id, code in role_rows:
            roles.append(code)
            role_ids.append(int(role_id))
        if role_ids:
            perm_rows = session.execute(
                select(SysRolePermission.permission_code).where(
                    SysRolePermission.role_id.in_(role_ids)
                )
            ).all()
            codes = {r[0] for r in perm_rows}
        return perm_cache.PermSnapshot(
            user_id=user_id,
            perm_version=int(user.perm_version),
            permission_codes=frozenset(codes),
            roles=tuple(roles),
        )

    def resolve_auth_context(self, run_token: str) -> "contracts.AuthContext":
        """M2-AG-01：run_token → AuthContext（shared/contracts 契约的 core 实现）。

        由组合根 bind_security 注册进 contracts.bind_authorization；
        agent 王国只经契约调用，不 import 本模块。
        """
        from backend.shared.contracts import contracts
        from backend.shared.security.deps import decode_token

        claims = decode_token(run_token)
        snap = self.resolve_snapshot(claims)
        return contracts.AuthContext(
            user_id=snap.user_id,
            roles=tuple(snap.roles),
            permission_codes=snap.permission_codes,
            perm_version=snap.perm_version,
        )

    def resolve_permissions(self, user_id: int) -> dict[str, Any]:
        """resolve_permissions(user) → {permission_codes, roles, perm_version}（任务卡口径）。"""
        snap = self.resolve_snapshot(
            {"user_id": int(user_id), "perm_version": 0}, check_session=False
        )
        return {
            "permission_codes": sorted(snap.permission_codes),
            "roles": list(snap.roles),
            "perm_version": snap.perm_version,
        }

    @staticmethod
    def explicit_resource_scope(
        session: Any, user_id: int, resource_type: str,
    ) -> list[int] | None:
        """无授权返回空集合，仅有效角色的显式通配返回 None。"""
        dimension = next((dim for dim, kind in SERVICE_GRANT_TYPES if kind == resource_type), None)
        if not dimension:
            return []
        now = utcnow()
        grants = session.scalars(
            select(ResourceGrant.resource_id)
            .join(SysRole, SysRole.role_id == ResourceGrant.subject_id)
            .join(SysUserRole, SysUserRole.role_id == SysRole.role_id)
            .where(
                SysUserRole.user_id == int(user_id), SysRole.status == "ACTIVE",
                ResourceGrant.subject_type == "ROLE", ResourceGrant.status == "ACTIVE",
                ResourceGrant.grant_dim == dimension, ResourceGrant.resource_type == resource_type,
                ResourceGrant.valid_from.is_(None) | (ResourceGrant.valid_from <= now),
                ResourceGrant.valid_to.is_(None) | (ResourceGrant.valid_to > now),
            )
        ).all()
        return None if None in grants else sorted(set(grants))

    @staticmethod
    def granted_resource_ids(
        session: Any, user_id: int, resource_type: str, resource_ids: list[int],
    ) -> list[int]:
        """仅合并启用角色当前有效的资源授权。"""
        ids = sorted(set(map(int, resource_ids)))
        dimension = next((dim for dim, kind in SERVICE_GRANT_TYPES if kind == resource_type), None)
        if not ids or not dimension:
            return []
        if resource_type == "KNOWLEDGE_SET":
            query = text(
                "SELECT ks_id FROM knowledge_set WHERE status = 'ACTIVE' AND ks_id IN :ids"
            ).bindparams(bindparam("ids", expanding=True))
            ids = sorted(session.scalars(query, {"ids": ids}).all())
        grants = AuthorizationService.explicit_resource_scope(session, user_id, resource_type)
        return ids if grants is None else sorted(set(ids).intersection(grants))

    # ---- 授权管理（security-critical：审计同事务 + perm_version 传播） -------

    @staticmethod
    def lock_role(session: Any, role_id: int, expected_revision: int | None = None) -> SysRole:
        role = session.get(SysRole, role_id, with_for_update=True, populate_existing=True)
        if role is None:
            raise ApiError("COMMON-0404", details={"role_id": role_id})
        if expected_revision is not None and role.revision != expected_revision:
            raise ApiError("COMMON-1409", details={"role_id": role_id, "current_revision": role.revision})
        return role

    @transactional("REQUIRED")
    def grant(
        self,
        subject_type: str,
        subject_id: int,
        grant_dim: str,
        resource_type: str,
        resource_id: int | None = None,
        scope_json: dict[str, Any] | None = None,
        operator: str = "system",
    ):
        """grant(g, operator)：授予 resource_grant，同事务传播 perm_version + 审计。"""
        session = current_session()
        assert session is not None
        if resource_type in ("DATASOURCE", "ASSET") and grant_dim != resource_type:
            raise ApiError("COMMON-0422", details={"field": "grant_dim"})
        if (grant_dim, resource_type) in SERVICE_GRANT_TYPES:
            if subject_type != "ROLE":
                raise ApiError("COMMON-0422", details={"field": "subject_type", "allowed": ["ROLE"]})
            self.lock_role(session, subject_id).revision += 1
        entry = ResourceGrant(
            subject_type=subject_type,
            subject_id=int(subject_id),
            grant_dim=grant_dim,
            resource_type=resource_type,
            resource_id=resource_id,
            scope_json=scope_json,
            status="ACTIVE",
        )
        session.add(entry)
        session.flush()
        self.bump_perm_version(session, self._affected_user_ids(session, subject_type, int(subject_id)))
        record(
            session,
            event_code=EVT_GRANT_CHANGED,
            subject_type=subject_type,
            subject_id=str(subject_id),
            object_type="resource_grant",
            object_id=str(entry.grant_id),
            result="SUCCESS",
            detail={"action": "grant", "grant_dim": grant_dim, "resource_type": resource_type,
                    "resource_id": resource_id, "operator": operator},
        )
        return int(entry.grant_id)

    @transactional("REQUIRED")
    def revoke_grant(self, grant_id: int, operator: str = "system") -> None:
        """revoke_grant（通道③，03 §6.3.1）：status=REVOKED + perm_version 递增 + 审计。"""
        session = current_session()
        assert session is not None
        entry = session.get(ResourceGrant, int(grant_id))
        if entry is None:
            raise ApiError("COMMON-0404", details={"grant_id": grant_id})
        if entry.subject_type == "ROLE":
            self.lock_role(session, entry.subject_id).revision += 1
        entry.status = "REVOKED"
        entry.updated_at = utcnow()
        entry.updated_by = operator
        self.bump_perm_version(session, self._affected_user_ids(session, entry.subject_type, int(entry.subject_id)))
        record(
            session,
            event_code=EVT_GRANT_CHANGED,
            subject_type=entry.subject_type,
            subject_id=str(entry.subject_id),
            object_type="resource_grant",
            object_id=str(grant_id),
            result="SUCCESS",
            detail={"action": "revoke", "operator": operator},
        )

    # ---- 服务授权（统一管理面：知识集/资产范围/工具集/智能体） -----------------
    @staticmethod
    def list_grants(
        session: Any, *, subject_type: str | None = None,
        subject_id: int | None = None, resource_type: str | None = None,
        status: str = "ACTIVE", page: int = 1, page_size: int | None = 50,
    ) -> dict:
        """resource_grant 分页查询（新授权在前；调用方负责补齐展示名）。"""
        stmt = select(ResourceGrant)
        if subject_type:
            stmt = stmt.where(ResourceGrant.subject_type == subject_type)
        if subject_id is not None:
            stmt = stmt.where(ResourceGrant.subject_id == int(subject_id))
        if resource_type:
            stmt = stmt.where(ResourceGrant.resource_type == resource_type)
        if status:
            stmt = stmt.where(ResourceGrant.status == status)
        total = int(session.scalar(
            select(func.count()).select_from(stmt.subquery())) or 0)
        rows = session.execute(
            stmt.order_by(ResourceGrant.grant_id.desc())
            .limit(page_size).offset((page - 1) * (page_size or 0))
        ).scalars().all()
        return {"items": [{
            "grant_id": int(r.grant_id), "subject_type": r.subject_type,
            "subject_id": int(r.subject_id), "grant_dim": r.grant_dim,
            "resource_type": r.resource_type,
            "resource_id": int(r.resource_id) if r.resource_id is not None else None,
            "scope_json": dict(r.scope_json or {}), "status": r.status,
            "valid_from": r.valid_from, "valid_to": r.valid_to,
            "created_at": r.created_at, "created_by": r.created_by,
            "updated_at": r.updated_at, "updated_by": r.updated_by,
        } for r in rows], "total": total, "page": page, "page_size": page_size}

    @staticmethod
    def list_grant_subjects(session: Any) -> list[dict[str, Any]]:
        """有 ACTIVE 服务授权的主体汇总（矩阵页左侧列表）。

        资源计数按 resource_type 聚合，通配记为一条。
        """
        rows = session.execute(
            select(ResourceGrant).join(SysRole, SysRole.role_id == ResourceGrant.subject_id)
            .where(ResourceGrant.status == "ACTIVE", ResourceGrant.subject_type == "ROLE",
                   SysRole.status == "ACTIVE")
        ).scalars().all()
        subjects: dict[tuple[str, int], dict[str, Any]] = {}
        for row in rows:
            key = (row.subject_type, int(row.subject_id))
            item = subjects.setdefault(key, {
                "subject_type": row.subject_type, "subject_id": int(row.subject_id),
                "grant_count": 0, "knowledge_set_count": 0,
                "tool_set_count": 0, "assistant_count": 0,
                "_ks": set(), "_tools": set(), "_assistants": set(), "_assets": set(), "_sources": set(),
                "updated_at": row.updated_at,
            })
            item["grant_count"] += 1
            rid = int(row.resource_id) if row.resource_id is not None else 0
            if row.resource_type == "KNOWLEDGE_SET":
                item["_ks"].add(rid)
            elif row.resource_type == "TOOL_SET":
                item["_tools"].add(rid)
            elif row.resource_type == "ASSISTANT":
                item["_assistants"].add(rid)
            elif row.resource_type == "ASSET":
                item["_assets"].add(rid)
            elif row.resource_type == "DATASOURCE":
                item["_sources"].add(rid)
            if row.updated_at and (
                item["updated_at"] is None or row.updated_at > item["updated_at"]
            ):
                item["updated_at"] = row.updated_at
        out: list[dict[str, Any]] = []
        for item in subjects.values():
            item["knowledge_set_count"] = len(item.pop("_ks"))
            item["tool_set_count"] = len(item.pop("_tools"))
            item["assistant_count"] = len(item.pop("_assistants"))
            item["asset_count"] = len(item.pop("_assets"))
            item["datasource_count"] = len(item.pop("_sources"))
            out.append(item)
        return sorted(out, key=lambda x: (x["subject_type"], x["subject_id"]))

    @staticmethod
    def subject_labels(session: Any, subject_type: str, ids: list[int]) -> dict[int, str]:
        """主体展示名（USER → 用户名/显示名；ROLE → 角色名）。"""
        unique = sorted({int(i) for i in ids})
        if not unique:
            return {}
        if subject_type == "USER":
            rows = session.execute(
                select(SysUserRef.sys_user_id, SysUserRef.username).where(
                    SysUserRef.sys_user_id.in_(unique))
            ).all()
            return {int(r[0]): str(r[1]) for r in rows}
        if subject_type == "ROLE":
            rows = session.execute(
                select(SysRole.role_id, SysRole.name).where(
                    SysRole.role_id.in_(unique))
            ).all()
            return {int(r[0]): str(r[1]) for r in rows}
        return {}

    @staticmethod
    def apply_grants(
        session: Any, subject_type: str, subject_id: int,
        entries: list[dict[str, Any]], *, dims: set[str] | None = None,
        operator: str = "system",
    ) -> dict:
        """全量替换某主体指定维度的服务授权（资源维度，不含 FUNCTION 权限码）。

        - dims 限定本次替换的维度（FUNCTION/DATA/TOOL/ASSISTANT）；None = 全部资源维度。
          未列入 dims 的维度原样保留，包括历史通配行；
        - 差异键 = (grant_dim, resource_type, resource_id)；scope_json 变化视为替换；
        - 缺失项置 REVOKED（保留历史），新增项写 ACTIVE；
        - 仅发生变更时递增受影响主体 perm_version，并写一条汇总审计。
        """
        import json

        subject_type = str(subject_type or "").upper()
        if subject_type != "ROLE":
            raise ApiError("COMMON-0422", details={"field": "subject_type", "allowed": ["ROLE"]})
        subject_id = int(subject_id)
        supported = {dim for dim, _ in SERVICE_GRANT_TYPES}
        managed = set(dims) if dims is not None else set(supported)
        if managed - supported:
            raise ApiError("COMMON-0422", details={
                "field": "dims", "reason": "unsupported_dimension",
                "dims": sorted(managed - supported)})
        role = session.get(SysRole, subject_id, with_for_update=True)
        if role is None:
            raise ApiError("COMMON-0404", details={
                "resource": "role", "role_id": subject_id})

        desired: dict[tuple[str, str, int | None], dict[str, Any]] = {}
        for raw in entries or []:
            grant_dim = str(raw.get("grant_dim") or "").upper()
            resource_type = str(raw.get("resource_type") or "").upper()
            if (grant_dim, resource_type) not in SERVICE_GRANT_TYPES:
                raise ApiError("COMMON-0422", details={
                    "field": "grants", "reason": "unsupported_dimension",
                    "grant_dim": grant_dim, "resource_type": resource_type})
            if grant_dim not in managed:
                raise ApiError("COMMON-0422", details={
                    "field": "grants", "reason": "dimension_not_selected",
                    "grant_dim": grant_dim})
            if raw.get("resource_id") == "*":
                desired[(grant_dim, resource_type, None)] = {
                    "grant_dim": grant_dim, "resource_type": resource_type,
                    "resource_id": None, "scope_json": {},
                }
                continue
            try:
                resource_id = int(raw.get("resource_id"))
            except (TypeError, ValueError):
                raise ApiError("COMMON-0422", details={
                    "field": "resource_id", "reason": "required"}) from None
            if resource_id <= 0:
                raise ApiError("COMMON-0422", details={
                    "field": "resource_id", "reason": "must_be_positive"})
            scope = raw.get("scope_json")
            if scope is not None and not isinstance(scope, dict):
                raise ApiError("COMMON-0422", details={
                    "field": "scope_json", "reason": "not_object"})
            desired[(grant_dim, resource_type, resource_id)] = {
                "grant_dim": grant_dim, "resource_type": resource_type,
                "resource_id": resource_id, "scope_json": scope or {},
            }

        existing = session.execute(
            select(ResourceGrant).where(
                ResourceGrant.subject_type == subject_type,
                ResourceGrant.subject_id == subject_id,
                ResourceGrant.status == "ACTIVE",
            )
        ).scalars().all()

        def _key(row: Any) -> tuple[str, str, int | None]:
            return (row.grant_dim, row.resource_type, row.resource_id)

        def _scope(row: Any) -> str:
            return json.dumps(row.scope_json or {}, sort_keys=True, default=str)

        by_key: dict[tuple[str, str, int | None], list[Any]] = {}
        for row in existing:
            if (row.grant_dim, row.resource_type) not in SERVICE_GRANT_TYPES:
                continue
            if row.grant_dim not in managed:
                continue
            by_key.setdefault(_key(row), []).append(row)

        keep: set[tuple[str, str, int | None]] = set()
        revoked: list[int] = []
        added = 0
        for key, row_list in by_key.items():
            want = desired.get(key)
            if want is None:
                for row in row_list:
                    row.status = "REVOKED"
                    row.updated_at = utcnow()
                    row.updated_by = operator
                    revoked.append(int(row.grant_id))
                continue
            target = json.dumps(want["scope_json"], sort_keys=True, default=str)
            matched = next((r for r in row_list if _scope(r) == target), None)
            if matched is not None:
                keep.add(key)
            for row in row_list:
                if row is matched:
                    continue
                row.status = "REVOKED"
                row.updated_at = utcnow()
                row.updated_by = operator
                revoked.append(int(row.grant_id))

        for key, want in desired.items():
            if key in keep:
                continue
            session.add(ResourceGrant(
                subject_type=subject_type, subject_id=subject_id,
                grant_dim=want["grant_dim"], resource_type=want["resource_type"],
                resource_id=want["resource_id"], scope_json=want["scope_json"],
                status="ACTIVE", created_by=operator, updated_by=operator,
            ))
            added += 1

        session.flush()
        if added or revoked:
            role.revision += 1
            AuthorizationService.bump_perm_version(
                session, AuthorizationService._affected_user_ids(
                    session, subject_type, subject_id))
            record(
                session, event_code=EVT_SERVICE_GRANT_CHANGED,
                subject_type=subject_type, subject_id=str(subject_id),
                object_type="resource_grant", object_id=f"{subject_type}:{subject_id}",
                result="SUCCESS",
                detail={"action": "replace", "added": added,
                        "revoked": len(revoked), "kept": len(keep),
                        "operator": operator},
            )
        return {"subject_type": subject_type, "subject_id": subject_id,
                "added": added, "revoked": len(revoked), "kept": len(keep),
                "changed": bool(added or revoked)}

    @transactional("REQUIRED")
    def set_role_permissions(self, role_id: int, codes: list[str], operator: str = "system") -> None:
        """set_role_permissions：全量替换角色权限码（码必须在 permissions.py 目录登记）。

        同事务递增该角色全部成员 perm_version（06 §3.5）+ 审计。
        """
        from backend.shared.security.permissions import exists as perm_exists

        for code in codes:
            if not perm_exists(code):
                raise ApiError("COMMON-0422", details={"reason": f"permission_code_not_registered: {code}"})
        session = current_session()
        assert session is not None
        role = self.lock_role(session, role_id)
        if role.code == "ADMIN" and not {"authorization:manage", "identity:manage"}.issubset(codes):
            raise ApiError("COMMON-0422", details={"reason": "admin_management_required"})
        role.revision += 1
        session.execute(delete(SysRolePermission).where(SysRolePermission.role_id == int(role_id)))
        for code in dict.fromkeys(codes):  # 去重保序
            session.add(SysRolePermission(role_id=int(role_id), permission_code=code))
        session.flush()
        self.bump_perm_version(session, self._affected_user_ids(session, "ROLE", int(role_id)))
        record(
            session,
            event_code=EVT_ROLE_PERM_CHANGED,
            subject_type="ROLE",
            subject_id=str(role_id),
            object_type="sys_role_permission",
            object_id=str(role_id),
            result="SUCCESS",
            detail={"codes": sorted(set(codes)), "operator": operator},
        )

    @transactional("REQUIRED")
    def assign_role(self, user_id: int, role_id: int, operator: str = "system") -> None:
        """assign_role：sys_user_role 增 → 该用户 perm_version+1 + 审计。"""
        session = current_session()
        assert session is not None
        if session.get(SysUserRef, int(user_id), with_for_update=True) is None:
            raise ApiError("COMMON-0404", details={"user_id": user_id})
        exists = session.execute(
            select(SysUserRole).where(
                SysUserRole.user_id == int(user_id), SysUserRole.role_id == int(role_id)
            )
        ).first()
        if exists is None:
            self._check_assignable(session, role_id)
            session.add(SysUserRole(user_id=int(user_id), role_id=int(role_id)))
            session.flush()
        self.bump_perm_version(session, [int(user_id)])
        record(
            session,
            event_code=EVT_USER_ROLE_CHANGED,
            subject_type="USER",
            subject_id=str(user_id),
            object_type="sys_user_role",
            object_id=str(role_id),
            result="SUCCESS",
            detail={"action": "assign", "operator": operator},
        )

    @transactional("REQUIRED")
    def remove_role(self, user_id: int, role_id: int, operator: str = "system") -> None:
        session = current_session()
        assert session is not None
        role = self.lock_role(session, role_id)
        if role.code == "ADMIN" and not self.count_other_active_admins(session, user_id):
            raise ApiError("COMMON-0409", details={"reason": "last_admin_protected"})
        session.execute(
            delete(SysUserRole).where(
                SysUserRole.user_id == int(user_id), SysUserRole.role_id == int(role_id)
            )
        )
        self._retire_migrated(session, role_id, operator)
        self.bump_perm_version(session, [int(user_id)])
        record(
            session,
            event_code=EVT_USER_ROLE_CHANGED,
            subject_type="USER",
            subject_id=str(user_id),
            object_type="sys_user_role",
            object_id=str(role_id),
            result="SUCCESS",
            detail={"action": "remove", "operator": operator},
        )

    # ---- 管理端读取（用户/角色/权限目录；供 /api/v1/users|roles|permissions）----

    @classmethod
    def _check_assignable(cls, session: Any, role_id: int) -> None:
        role = cls.lock_role(session, role_id)
        if role.code.startswith("MIGRATED_") or role.status != "ACTIVE":
            raise ApiError("COMMON-0409", details={"reason": "role_not_assignable", "role_id": role_id})

    def _retire_migrated(self, session: Any, role_id: int, operator: str) -> None:
        role = self.lock_role(session, role_id)
        if role.code.startswith("MIGRATED_") and not session.scalar(
            select(func.count()).select_from(SysUserRole).where(SysUserRole.role_id == role_id)
        ):
            self.delete_role(role_id, operator=operator)

    @staticmethod
    def roles_for_users(session: Any, user_ids: list[int]) -> dict[int, list[str]]:
        """批量取用户角色码（避免 identity 横向 import authorization 模型）。"""
        ids = sorted({int(u) for u in user_ids})
        if not ids:
            return {}
        rows = session.execute(
            select(SysUserRole.user_id, SysRole.code)
            .join(SysRole, SysRole.role_id == SysUserRole.role_id)
            .where(SysUserRole.user_id.in_(ids))
            .order_by(SysUserRole.user_id, SysRole.code)
        ).all()
        out: dict[int, list[str]] = {}
        for user_id, code in rows:
            out.setdefault(int(user_id), []).append(str(code))
        return out

    @transactional("REQUIRED")
    def list_roles(self) -> list[dict[str, Any]]:
        """角色列表：含权限码数量与成员数量（管理页只读聚合）。"""
        session = current_session()
        assert session is not None
        roles = session.execute(select(SysRole).order_by(SysRole.role_id)).scalars().all()
        perm_counts = dict(
            session.execute(
                select(SysRolePermission.role_id, func.count())
                .group_by(SysRolePermission.role_id)
            ).all()
        )
        user_counts = dict(
            session.execute(
                select(SysUserRole.role_id, func.count()).group_by(SysUserRole.role_id)
            ).all()
        )
        return [
            {
                "role_id": int(r.role_id),
                "code": r.code,
                "name": r.name,
                "description": r.description,
                "is_builtin": bool(r.is_builtin),
                "status": r.status,
                "revision": int(r.revision),
                "permission_count": int(perm_counts.get(r.role_id, 0)),
                "user_count": int(user_counts.get(r.role_id, 0)),
            }
            for r in roles
        ]

    @transactional("REQUIRED")
    def role_permissions(self, role_id: int) -> list[str]:
        session = current_session()
        assert session is not None
        if session.get(SysRole, int(role_id)) is None:
            raise ApiError("COMMON-0404", details={"role_id": role_id})
        rows = session.execute(
            select(SysRolePermission.permission_code)
            .where(SysRolePermission.role_id == int(role_id))
            .order_by(SysRolePermission.permission_code)
        ).all()
        return [str(r[0]) for r in rows]

    @transactional("REQUIRED")
    def user_role_ids(self, user_id: int) -> list[int]:
        session = current_session()
        assert session is not None
        rows = session.execute(
            select(SysUserRole.role_id)
            .where(SysUserRole.user_id == int(user_id))
            .order_by(SysUserRole.role_id)
        ).all()
        return [int(r[0]) for r in rows]

    @staticmethod
    def permission_catalog() -> list[dict[str, Any]]:
        """权限码目录（shared/security/permissions.py 唯一来源）。

        含中文模块 `group`/`group_order` 与面向使用者的 `description`，
        供角色配置页按模块分组、用中文勾选。
        """
        from backend.shared.security.permissions import catalog_rows

        return catalog_rows()

    @transactional("REQUIRED")
    def create_role(
        self, code: str, name: str, description: str | None = None,
        operator: str = "system",
    ) -> int:
        from backend.shared.common.ids import new_public_id

        session = current_session()
        assert session is not None
        if code.upper().startswith("MIGRATED_"):
            raise ApiError("COMMON-0422", details={"reason": "reserved_role_code"})
        dup = session.execute(select(SysRole).where(SysRole.code == code)).scalar_one_or_none()
        if dup is not None:
            raise ApiError("COMMON-0409", details={"reason": "role_code_exists", "code": code})
        role = SysRole(
            public_id=new_public_id(), code=code, name=name,
            description=description, is_builtin=False, status="ACTIVE",
            created_by=operator, updated_by=operator,
        )
        session.add(role)
        session.flush()
        record(
            session, event_code=EVT_ROLE_CHANGED, subject_type="ROLE",
            subject_id=str(role.role_id), object_type="sys_role",
            object_id=str(role.role_id), result="SUCCESS",
            detail={"action": "create", "code": code, "operator": operator},
        )
        return int(role.role_id)

    @transactional("REQUIRED")
    def update_role(
        self, role_id: int, name: str | None = None, description: str | None = None,
        status: str | None = None, expected_revision: int | None = None,
        operator: str = "system",
    ) -> None:
        session = current_session()
        assert session is not None
        role = self.lock_role(session, role_id, expected_revision)
        if status is not None and status not in ("ACTIVE", "DISABLED"):
            raise ApiError("COMMON-0422", details={"field": "status", "reason": "invalid_status"})
        if (role.is_builtin or role.code == "ADMIN") and status == "DISABLED":
            raise ApiError("COMMON-0422", details={"reason": "builtin_role_cannot_disable"})
        if name is not None:
            role.name = name
        if description is not None:
            role.description = description
        if status is not None and status != role.status:
            self.bump_perm_version(session, self._affected_user_ids(session, "ROLE", role_id))
            role.status = status
        role.revision = int(role.revision) + 1
        role.updated_at = utcnow()
        role.updated_by = operator
        session.flush()
        record(
            session, event_code=EVT_ROLE_CHANGED, subject_type="ROLE",
            subject_id=str(role_id), object_type="sys_role",
            object_id=str(role_id), result="SUCCESS",
            detail={"action": "update", "operator": operator},
        )

    # ---- 用户删除辅助（identity.delete_user 调用；避免跨模块直接引用 ORM） ----
    @staticmethod
    def user_has_role_code(session: Any, user_id: int, code: str) -> bool:
        row = session.execute(
            select(SysUserRole.user_id)
            .join(SysRole, SysRole.role_id == SysUserRole.role_id)
            .where(SysUserRole.user_id == int(user_id), SysRole.code == str(code))
            .limit(1)
        ).first()
        return row is not None

    @staticmethod
    def count_other_active_admins(session: Any, user_id: int) -> int:
        admin_ids = session.scalars(select(SysRole.role_id).where(SysRole.code == "ADMIN").with_for_update()).all()
        return int(session.execute(
            select(func.count()).select_from(SysUserRole)
            .join(SysUserRef, SysUserRef.sys_user_id == SysUserRole.user_id)
            .where(
                SysUserRole.role_id.in_(admin_ids),
                SysUserRole.user_id != int(user_id),
                SysUserRef.status == "ACTIVE",
            )
        ).scalar_one() or 0)

    @staticmethod
    def purge_user_bindings(
        session: Any, user_id: int, operator: str = "system",
    ) -> None:
        """删除用户前清理角色关联与资源授权（幂等）。

        `MIGRATED_*` 是 m4_0026 按用户生成的历史资源角色，按设计只服务一个人。
        若该用户是唯一成员，连角色及其授权一并删除，避免角色被再次分配后
        继承已离职用户的资源范围；有其他成员时只解除本用户绑定。
        """
        uid = int(user_id)
        bound = session.execute(
            select(SysRole.role_id, SysRole.code)
            .join(SysUserRole, SysUserRole.role_id == SysRole.role_id)
            .where(SysUserRole.user_id == uid)
        ).all()
        for role_id, code in bound:
            if not str(code).startswith("MIGRATED_"):
                continue
            members = int(session.execute(
                select(func.count()).select_from(SysUserRole)
                .where(SysUserRole.role_id == int(role_id))
            ).scalar_one() or 0)
            if members != 1:
                continue
            session.execute(delete(ResourceGrant).where(
                ResourceGrant.subject_type == "ROLE",
                ResourceGrant.subject_id == int(role_id)))
            session.execute(delete(SysRolePermission).where(
                SysRolePermission.role_id == int(role_id)))
            session.execute(delete(SysUserRole).where(
                SysUserRole.role_id == int(role_id)))
            session.execute(delete(SysRole).where(SysRole.role_id == int(role_id)))
            record(
                session, event_code=EVT_ROLE_CHANGED, subject_type="ROLE",
                subject_id=str(int(role_id)), object_type="sys_role",
                object_id=str(int(role_id)), result="SUCCESS",
                detail={"action": "delete_migrated_with_user",
                        "user_id": uid, "code": str(code), "operator": operator},
            )
        session.execute(delete(SysUserRole).where(SysUserRole.user_id == uid))
        session.execute(delete(ResourceGrant).where(
            ResourceGrant.subject_type == "USER",
            ResourceGrant.subject_id == uid,
        ))

    @classmethod
    def purge_resource_grants(
        cls, session: Any, resource_type: str, resource_id: int,
        operator: str = "system",
    ) -> int:
        """资源对象删除时清理指向它的授权（避免悬空 grant），并传播 perm_version。"""
        rows = session.scalars(select(ResourceGrant).where(
            ResourceGrant.resource_type == resource_type,
            ResourceGrant.resource_id == int(resource_id),
            ResourceGrant.status == "ACTIVE",
        )).all()
        if not rows:
            return 0
        user_ids: list[int] = []
        for kind, sid in sorted({(g.subject_type, g.subject_id) for g in rows}):
            if kind == "ROLE":
                role = session.get(SysRole, sid, with_for_update=True)
                if role:
                    role.revision += 1
            user_ids.extend(cls._affected_user_ids(session, kind, int(sid)))
        for grant in rows:
            grant.status = "REVOKED"
            grant.updated_by = operator
            grant.updated_at = utcnow()
        session.flush()
        cls.bump_perm_version(session, user_ids)
        record(
            session, event_code=EVT_GRANT_CHANGED, subject_type="RESOURCE",
            subject_id=str(int(resource_id)), object_type="resource_grant",
            object_id=f"{resource_type}:{int(resource_id)}", result="SUCCESS",
            detail={"action": "purge_for_deleted_resource",
                    "resource_type": resource_type,
                    "resource_id": int(resource_id), "revoked": len(rows),
                    "operator": operator},
        )
        return len(rows)

    @transactional("REQUIRED")
    def delete_role(self, role_id: int, operator: str = "system") -> None:
        session = current_session()
        assert session is not None
        role = self.lock_role(session, role_id)
        if role.is_builtin or role.code == "ADMIN":
            raise ApiError("COMMON-0409", details={"reason": "builtin_role_protected"})
        members = session.execute(
            select(func.count()).select_from(SysUserRole)
            .where(SysUserRole.role_id == int(role_id))
        ).scalar_one()
        if int(members) > 0:
            raise ApiError("COMMON-0409", details={
                "reason": "role_has_members", "user_count": int(members)})
        session.execute(delete(SysRolePermission).where(SysRolePermission.role_id == int(role_id)))
        session.execute(delete(SysUserRole).where(SysUserRole.role_id == int(role_id)))
        session.execute(delete(ResourceGrant).where(
            ResourceGrant.subject_type == "ROLE", ResourceGrant.subject_id == role_id))
        session.delete(role)
        session.flush()
        record(
            session, event_code=EVT_ROLE_CHANGED, subject_type="ROLE",
            subject_id=str(role_id), object_type="sys_role",
            object_id=str(role_id), result="SUCCESS",
            detail={"action": "delete", "operator": operator},
        )

    @transactional("REQUIRED")
    def set_user_roles(self, user_id: int, role_ids: list[int], operator: str = "system") -> None:
        """全量替换用户角色（差异写库；同事务 perm_version 传播 + 审计）。"""
        session = current_session()
        assert session is not None
        if session.get(SysUserRef, int(user_id), with_for_update=True) is None:
            raise ApiError("COMMON-0404", details={"user_id": user_id})
        wanted = {int(r) for r in role_ids}
        admin_id = session.scalar(select(SysRole.role_id).where(SysRole.code == "ADMIN").with_for_update())
        existing = {
            int(r[0]) for r in session.execute(
                select(SysUserRole.role_id).where(SysUserRole.user_id == int(user_id))
            ).all()
        }
        if admin_id in existing - wanted and not self.count_other_active_admins(session, user_id):
            raise ApiError("COMMON-0409", details={"reason": "last_admin"})
        for role_id in sorted(wanted - existing):
            self._check_assignable(session, role_id)
            session.add(SysUserRole(user_id=int(user_id), role_id=role_id))
        for role_id in sorted(existing - wanted):
            session.execute(delete(SysUserRole).where(
                SysUserRole.user_id == int(user_id),
                SysUserRole.role_id == role_id,
            ))
            self._retire_migrated(session, role_id, operator)
        if wanted != existing:
            session.flush()
            self.bump_perm_version(session, [int(user_id)])
            record(
                session, event_code=EVT_USER_ROLE_CHANGED, subject_type="USER",
                subject_id=str(user_id), object_type="sys_user_role",
                object_id=str(user_id), result="SUCCESS",
                detail={"action": "set", "role_ids": sorted(wanted), "operator": operator},
            )
