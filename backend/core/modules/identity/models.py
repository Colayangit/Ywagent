"""identity 域 ORM 模型（06 §3.1/3.2/3.8/3.9；sys_user 建于 m0_0001，m0_0003 补 org_id）。

sys_* 与金仓系统视图撞名：全部显式 schema="public"。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, LargeBinary, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class IdentityBase(DeclarativeBase):
    """identity 域独立 Base（仅映射，不定义 schema 演进）。"""


class SysUser(IdentityBase):
    """sys_user（06 §3.1）。"""

    __tablename__ = "sys_user"
    __table_args__ = {"schema": "public"}

    sys_user_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    display_name: Mapped[str] = mapped_column(String(128))
    org_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")  # ACTIVE/LOCKED/DISABLED
    perm_version: Mapped[int] = mapped_column(BigInteger, default=1)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")


class SysOrg(IdentityBase):
    """sys_org（06 §3.2）：物化路径 org_path，深度上限 8。"""

    __tablename__ = "sys_org"
    __table_args__ = {"schema": "public"}

    org_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(128))
    code: Mapped[str] = mapped_column(String(64), unique=True)
    org_path: Mapped[str] = mapped_column(String(512), unique=True)
    org_level: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")


class SysSession(IdentityBase):
    """sys_session（06 §3.8）：可撤销会话，撤销=写 revoked_at（即时生效）。"""

    __tablename__ = "sys_session"
    __table_args__ = {"schema": "public"}

    session_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("public.sys_user.sys_user_id"), index=True)
    token_jti: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    login_mode: Mapped[str] = mapped_column(String(16), default="PASSWORD")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")


class Credential(IdentityBase):
    """credential（06 §3.9）：AES-256-GCM 密文，库中无明文。"""

    __tablename__ = "credential"
    __table_args__ = {"schema": "public"}

    credential_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    cred_type: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    cipher_text: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(default=1)
    ref_key: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_module: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")
