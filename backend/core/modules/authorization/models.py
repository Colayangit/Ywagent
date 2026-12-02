"""authorization 域 ORM 模型（06 §3.3/3.4/3.5/3.10；sys_user 只读/计数更新映射）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class AuthorizationBase(DeclarativeBase):
    """authorization 域独立 Base（仅映射，不定义 schema 演进）。"""


class SysUserRef(AuthorizationBase):
    """sys_user 只读/perm_version 递增用最小映射（属主模型在 identity）。"""

    __tablename__ = "sys_user"
    __table_args__ = {"schema": "public"}

    sys_user_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    org_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    perm_version: Mapped[int] = mapped_column(BigInteger, default=1)


class SysRole(AuthorizationBase):
    """sys_role（06 §3.3，A 档）。"""

    __tablename__ = "sys_role"
    __table_args__ = {"schema": "public"}

    role_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(String(256))
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")


class SysUserRole(AuthorizationBase):
    """sys_user_role（06 §3.4，C 档纯关联）。"""

    __tablename__ = "sys_user_role"
    __table_args__ = {"schema": "public"}

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("public.sys_user.sys_user_id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("public.sys_role.role_id"), primary_key=True)


class SysRolePermission(AuthorizationBase):
    """sys_role_permission（06 §3.5，C 档；权限码目录在 shared/security/permissions.py）。"""

    __tablename__ = "sys_role_permission"
    __table_args__ = {"schema": "public"}

    role_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("public.sys_role.role_id"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(String(64), primary_key=True)


class ResourceGrant(AuthorizationBase):
    """resource_grant（06 §3.10 四维授权：FUNCTION/DATA/TOOL/ASSISTANT）。"""

    __tablename__ = "resource_grant"
    __table_args__ = {"schema": "public"}

    grant_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    subject_type: Mapped[str] = mapped_column(String(16))  # USER/ROLE/APP/SERVICE
    subject_id: Mapped[int] = mapped_column(BigInteger)
    grant_dim: Mapped[str] = mapped_column(String(16))
    scope_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[int | None] = mapped_column(BigInteger)  # NULL=通配
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")  # ACTIVE/REVOKED
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")
