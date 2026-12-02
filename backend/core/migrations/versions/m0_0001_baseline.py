"""M0 基线迁移（M0-DB-06）：sys_user / biz_no_seq / job / session_state / message。

06 §1 两库通用规则：IDENTITY 主键（BY DEFAULT）、timestamptz UTC、
审计四列（B 档业务表含 updated_*，任务卡统一按四列全）、
活跃态唯一用可空激活键（job.idempotency_key、message(session_id, client_message_id)
普通唯一均可，多 NULL 不互相阻挡）、禁用部分唯一索引。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0_0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # sys_user 与金仓系统视图 sys_catalog.sys_user 撞名：显式 schema=public
    # 避免 DROP 时解析到系统视图（"must be owner of view sys_user"）。
    op.create_table(
        "sys_user",
        sa.Column("sys_user_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("perm_version", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("username", name="ux_sys_user_username"),
        schema="public",
    )

    op.create_table(
        "biz_no_seq",
        sa.Column("prefix", sa.String(8), primary_key=True),
        sa.Column("seq", sa.BigInteger, nullable=False, server_default="0"),
    )

    op.create_table(
        "job",
        sa.Column("job_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32)),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("business_key", sa.String(256)),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        # 可空激活键唯一（06 §1.1 R1）：活跃 job 同 idempotency_key 唯一，终态置 NULL
        sa.Column("idempotency_key", sa.String(320)),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("execution_token", sa.BigInteger),
        sa.Column("next_retry_at", sa.DateTime(timezone=True)),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="8"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cancel_requested", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("checkpoint_json", sa.JSON),
        sa.Column("error_summary", sa.Text),
        sa.Column("side_effect_started_at", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_job_public_id"),
        sa.UniqueConstraint("idempotency_key", name="ux_job_idempotency_key"),
    )
    op.create_index("ix_job_status_lease_until", "job", ["status", "lease_until"])
    op.create_index("ix_job_status_next_retry_at", "job", ["status", "next_retry_at"])
    op.create_index("ix_job_type_created_at", "job", ["type", "created_at"])

    op.create_table(
        "session_state",
        sa.Column("session_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("user_id", sa.BigInteger),
        sa.Column("capability", sa.String(32)),
        sa.Column("state_json", sa.JSON),
        sa.Column("state_revision", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_session_state_public_id"),
    )

    op.create_table(
        "message",
        sa.Column("message_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("session_id", sa.BigInteger, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text),
        sa.Column("client_message_id", sa.String(64)),
        sa.Column("citations_json", sa.JSON),
        sa.Column("tool_trace_json", sa.JSON),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["session_id"], ["session_state.session_id"], name="fk_message_session"),
        sa.UniqueConstraint("public_id", name="ux_message_public_id"),
        # 普通唯一（client_message_id 可空；两库多 NULL 不阻挡）——06 §13 口径
        sa.UniqueConstraint("session_id", "client_message_id", name="ux_message_session_client_msg"),
    )


def downgrade() -> None:
    op.drop_table("message")
    op.drop_table("session_state")
    op.drop_index("ix_job_type_created_at", table_name="job")
    op.drop_index("ix_job_status_next_retry_at", table_name="job")
    op.drop_index("ix_job_status_lease_until", table_name="job")
    op.drop_table("job")
    op.drop_table("biz_no_seq")
    op.drop_table("sys_user", schema="public")
