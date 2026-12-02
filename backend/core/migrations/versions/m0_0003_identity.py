"""M0-ID-02 身份与授权迁移：sys_org / sys_role / sys_user_role / sys_role_permission /
sys_session / credential / resource_grant / audit_log + sys_user 补 org_id（06 §3）。

- sys_user 与金仓系统视图撞名：全部 sys_* DDL 显式 schema="public"。
- audit_log 为追加写表（06 §3.11）：仅 created_at/created_by，无 updated_*。
- sys_user_role / sys_role_permission 为 C 档纯关联（06 §3.4/3.5）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0_0003_identity"
down_revision = "m0_0002_task_engine"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # ---- sys_org（06 §3.2）----
    op.create_table(
        "sys_org",
        sa.Column("org_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("parent_id", sa.BigInteger),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("org_path", sa.String(512), nullable=False),  # 物化路径 /1/5/12/
        sa.Column("org_level", sa.Integer, nullable=False, server_default="1"),  # 深度上限 8（level 为金仓保留字）
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["parent_id"], ["sys_org.org_id"], name="fk_sys_org_parent"),
        sa.UniqueConstraint("code", name="ux_sys_org_code"),
        sa.UniqueConstraint("org_path", name="ux_sys_org_org_path"),
        schema="public",
    )
    # ---- sys_user 补 org_id（06 §3.1）----
    op.add_column(
        "sys_user",
        sa.Column("org_id", sa.BigInteger),
        schema="public",
    )
    # FK 用原生 SQL（金仓 alembic 方言对 create_foreign_key schema 传参支持不一致）
    op.execute("ALTER TABLE public.sys_user ADD CONSTRAINT fk_sys_user_org FOREIGN KEY (org_id) REFERENCES public.sys_org (org_id)")
    # 06 §3.1 其余补列（m0_0001 只建了骨架列）
    op.add_column("sys_user", sa.Column("last_login_at", sa.DateTime(timezone=True)), schema="public")

    # ---- sys_role（A 档，06 §3.3）----
    op.create_table(
        "sys_role",
        sa.Column("role_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(256)),
        sa.Column("is_builtin", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("code", name="ux_sys_role_code"),
        sa.UniqueConstraint("public_id", name="ux_sys_role_public_id"),
        schema="public",
    )

    # ---- sys_user_role（C 档，06 §3.4）----
    op.create_table(
        "sys_user_role",
        sa.Column("user_id", sa.BigInteger, nullable=False),
        sa.Column("role_id", sa.BigInteger, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["public.sys_user.sys_user_id"], name="fk_sys_user_role_user"),
        sa.ForeignKeyConstraint(["role_id"], ["public.sys_role.role_id"], name="fk_sys_user_role_role"),
        sa.UniqueConstraint("user_id", "role_id", name="ux_sys_user_role"),
        schema="public",
    )

    # ---- sys_role_permission（C 档，06 §3.5）----
    op.create_table(
        "sys_role_permission",
        sa.Column("role_id", sa.BigInteger, nullable=False),
        sa.Column("permission_code", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["public.sys_role.role_id"], name="fk_sys_role_perm_role"),
        sa.UniqueConstraint("role_id", "permission_code", name="ux_sys_role_permission"),
        schema="public",
    )

    # ---- sys_session（06 §3.8：可撤销会话）----
    op.create_table(
        "sys_session",
        sa.Column("session_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger, nullable=False),
        sa.Column("token_jti", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(256)),
        sa.Column("login_mode", sa.String(16), nullable=False, server_default="PASSWORD"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.ForeignKeyConstraint(["user_id"], ["public.sys_user.sys_user_id"], name="fk_sys_session_user"),
        sa.UniqueConstraint("token_jti", name="ux_sys_session_token_jti"),
        schema="public",
    )
    op.create_index("ix_sys_session_user_id", "sys_session", ["user_id"], schema="public")

    # ---- credential（06 §3.9：AES-256-GCM 密文，无明文）----
    op.create_table(
        "credential",
        sa.Column("credential_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("cred_type", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("cipher_text", sa.LargeBinary, nullable=False),
        sa.Column("key_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("ref_key", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("rotated_at", sa.DateTime(timezone=True)),
        sa.Column("owner_module", sa.String(32)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("ref_key", name="ux_credential_ref_key"),
        schema="public",
    )

    # ---- resource_grant（06 §3.10 四维授权）----
    op.create_table(
        "resource_grant",
        sa.Column("grant_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("subject_type", sa.String(16), nullable=False),  # USER/ROLE/APP/SERVICE
        sa.Column("subject_id", sa.BigInteger, nullable=False),
        sa.Column("grant_dim", sa.String(16), nullable=False),     # FUNCTION/DATA/TOOL/ASSISTANT
        sa.Column("scope_json", sa.JSON),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.BigInteger),                   # NULL=通配
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        sa.Column("valid_to", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),  # ACTIVE/REVOKED
        *_AUDIT_COLS,
        schema="public",
    )
    op.create_index("ix_resource_grant_subject", "resource_grant", ["subject_type", "subject_id", "grant_dim"], schema="public")
    op.create_index("ix_resource_grant_resource", "resource_grant", ["resource_type", "resource_id"], schema="public")

    # ---- audit_log（06 §3.11：追加写，仅 created_at/created_by）----
    op.create_table(
        "audit_log",
        sa.Column("log_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("event_code", sa.String(64), nullable=False),
        sa.Column("subject_type", sa.String(16)),
        sa.Column("subject_id", sa.String(64)),
        sa.Column("object_type", sa.String(32)),
        sa.Column("object_id", sa.String(64)),
        sa.Column("detail_json", sa.JSON),
        sa.Column("result", sa.String(16), nullable=False),        # SUCCESS/DENIED
        sa.Column("request_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        schema="public",
    )
    op.create_index("ix_audit_log_event_created", "audit_log", ["event_code", "created_at"], schema="public")
    op.create_index("ix_audit_log_object_created", "audit_log", ["object_type", "object_id", "created_at"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_audit_log_object_created", table_name="audit_log", schema="public")
    op.drop_index("ix_audit_log_event_created", table_name="audit_log", schema="public")
    op.drop_table("audit_log", schema="public")
    op.drop_index("ix_resource_grant_resource", table_name="resource_grant", schema="public")
    op.drop_index("ix_resource_grant_subject", table_name="resource_grant", schema="public")
    op.drop_table("resource_grant", schema="public")
    op.drop_table("credential", schema="public")
    op.drop_index("ix_sys_session_user_id", table_name="sys_session", schema="public")
    op.drop_table("sys_session", schema="public")
    op.drop_table("sys_role_permission", schema="public")
    op.drop_table("sys_user_role", schema="public")
    op.drop_table("sys_role", schema="public")
    op.execute("ALTER TABLE public.sys_user DROP CONSTRAINT fk_sys_user_org")
    op.drop_column("sys_user", "last_login_at", schema="public")
    op.drop_column("sys_user", "org_id", schema="public")
    op.drop_table("sys_org", schema="public")
