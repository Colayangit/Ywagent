"""business/authorization Service（M0-ID-04/AU，03 §20）。

- resolve_permissions：权威解析（会话吊销 AUTH-1003 校验 + 角色权限码 + perm_version）。
- perm_version 传播（06 §3.5）：resource_grant / sys_user_role / sys_role_permission /
  组织变更写操作同事务递增受影响用户 perm_version，提交后 perm_cache.invalidate 广播。
- set_role_permissions / grant / revoke_grant：security-critical，审计同事务。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, text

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

EVT_GRANT_CHANGED = "authz_grant_changed"
EVT_ROLE_PERM_CHANGED = "authz_role_perm_changed"
EVT_USER_ROLE_CHANGED = "authz_user_role_changed"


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
    def granted_resource_ids(
        session: Any, user_id: int, resource_type: str, resource_ids: list[int],
    ) -> list[int]:
        """数据维度裁剪（AC-02，06 §3.10）：resource_ids ∩ 主体 ACTIVE 授权。

        - resource_id NULL = 通配（该 resource_type 全量放行）；
        - 仅统计 USER 主体（ROLE 授权经 resolve_snapshot 权限码维度，不走本方法）。
        返回入参中获授权的子集（保序去重）。
        """
        ids = sorted({int(i) for i in resource_ids})
        if not ids:
            return []
        rows = session.execute(
            select(ResourceGrant.resource_id).where(
                ResourceGrant.subject_type == "USER",
                ResourceGrant.subject_id == int(user_id),
                ResourceGrant.resource_type == resource_type,
                ResourceGrant.status == "ACTIVE",
            )
        ).all()
        granted = {int(r[0]) for r in rows if r[0] is not None}
        wildcard = any(r[0] is None for r in rows)
        if wildcard:
            return ids
        return [i for i in ids if i in granted]

    # ---- 授权管理（security-critical：审计同事务 + perm_version 传播） -------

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
        role = session.get(SysRole, int(role_id))
        if role is None:
            raise ApiError("COMMON-0404", details={"role_id": role_id})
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
        exists = session.execute(
            select(SysUserRole).where(
                SysUserRole.user_id == int(user_id), SysUserRole.role_id == int(role_id)
            )
        ).first()
        if exists is None:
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
        session.execute(
            delete(SysUserRole).where(
                SysUserRole.user_id == int(user_id), SysUserRole.role_id == int(role_id)
            )
        )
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
