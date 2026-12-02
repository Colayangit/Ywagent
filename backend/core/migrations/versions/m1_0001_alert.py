"""M1-AL-01 告警域迁移：alert_source / alert_source_contract / alert_delivery /
alert_receive_log / alert_episode / delivery_processing（06 §2.1/§4）。

- alert_delivery：原始报文不可变（只含 created_at/by 审计列，无 UPDATE 语义）；
  去重 UX(source_id, delivery_key) 按普通唯一约束（06 §1.1 R1 口径：多 NULL 不阻挡，
  不建部分唯一索引；R6：去重键不含分区键，故不分区，体量靠冷热归档控制）。
- alert_episode：并发归并走可空激活键 open_key（06 §1.1 R1 / 04 §3）：
  OPEN/RECOVERY_PENDING 时 = fingerprint，RECOVERED/MERGED 同一 UPDATE 置 NULL。
- delivery_processing：领域待办（02 §4 P1-5：每条告警不建 job），
  delivery_id 主键唯一；q.episode 消费端 FOR UPDATE SKIP LOCKED 领取（locked_by/locked_until）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0001_alert"
down_revision = "m0_0005_reconciliation"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # 4.1 alert_source（A 档可变聚合根）
    op.create_table(
        "alert_source",
        sa.Column("source_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("source_type", sa.String(16), nullable=False),      # WEBHOOK/POLLING/PROBE/MONITOR_ADAPTER
        sa.Column("auth_type", sa.String(16), nullable=False),        # CREDENTIAL/HMAC
        sa.Column("auth_credential_ref", sa.BigInteger),              # 逻辑引用 credential（跨生命周期不建 FK）
        # M0 简化：bearer 与 source_token 明文比对（TODO M1：换 credential 密文校验）
        sa.Column("source_token", sa.String(128)),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("rate_limit_per_min", sa.Integer, nullable=False, server_default="1000"),
        sa.Column("bp_concurrency", sa.Integer, nullable=False, server_default="8"),
        sa.Column("bp_batch_max", sa.Integer, nullable=False, server_default="500"),
        sa.Column("circuit_state", sa.String(16), nullable=False, server_default="CLOSED"),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_alert_source_public_id"),
        sa.UniqueConstraint("code", name="ux_alert_source_code"),
        schema="public",
    )

    # 4.2 alert_source_contract（来源契约六项，B 档）
    op.create_table(
        "alert_source_contract",
        sa.Column("contract_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("source_id", sa.BigInteger, nullable=False),
        sa.Column("supports_retry", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("supports_backfill", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("delivery_id_field", sa.String(64), nullable=False, server_default="delivery_key"),
        sa.Column("retry_window_s", sa.Integer),
        sa.Column("max_batch_size", sa.Integer, nullable=False, server_default="500"),
        sa.Column("reconciliation_mode", sa.String(32), nullable=False, server_default="DELIVERY_LOG"),
        sa.Column("reliability_note", sa.Text),
        sa.Column("recovery_confirm_window_s", sa.Integer, nullable=False, server_default="300"),
        sa.Column("no_recovery_timeout_s", sa.Integer, nullable=False, server_default="86400"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("source_id", name="ux_alert_source_contract_source"),
        schema="public",
    )

    # 4.3 alert_delivery（不可变原始投递；只带 created_at/by）
    op.create_table(
        "alert_delivery",
        sa.Column("delivery_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("source_id", sa.BigInteger, nullable=False),
        sa.Column("delivery_key", sa.String(256), nullable=False),
        sa.Column("raw_payload_json", sa.JSON, nullable=False),
        sa.Column("standard_fields_json", sa.JSON),
        sa.Column("asset_id", sa.BigInteger),
        sa.Column("match_status", sa.String(16)),
        sa.Column("source_captured_at", sa.DateTime(timezone=True)),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("source_timezone", sa.String(64)),
        sa.Column("episode_id", sa.BigInteger),
        sa.Column("derived_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("is_recovery", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("backfill_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("late_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("batch_no", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.UniqueConstraint("public_id", name="ux_alert_delivery_public_id"),
        sa.UniqueConstraint("source_id", "delivery_key", name="ux_alert_delivery_key"),
        schema="public",
    )
    op.create_index("ix_alert_delivery_created_at", "alert_delivery", ["created_at"], schema="public")
    op.create_index(
        "ix_alert_delivery_source_captured", "alert_delivery",
        ["source_id", "source_captured_at"], schema="public",
    )

    # 4.3a alert_receive_log（B 档审计，不做唯一）
    op.create_table(
        "alert_receive_log",
        sa.Column("receive_log_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("source_id", sa.BigInteger, nullable=False),
        sa.Column("request_id", sa.String(64)),
        sa.Column("delivery_key", sa.String(256)),
        sa.Column("batch_size", sa.Integer, nullable=False, server_default="0"),
        sa.Column("result", sa.String(24), nullable=False),   # ACCEPTED/DUPLICATE/REJECTED/RATE_LIMITED
        sa.Column("reason", sa.String(256)),
        sa.Column("delivery_id", sa.BigInteger),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        schema="public",
    )
    op.create_index(
        "ix_alert_receive_log_source_time", "alert_receive_log",
        ["source_id", "received_at"], schema="public",
    )

    # 4.4 alert_episode（A 档；open_key 可空激活键，06 §1.1 R1）
    op.create_table(
        "alert_episode",
        sa.Column("episode_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("source_id", sa.BigInteger, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("open_key", sa.String(64)),                  # 激活键：活跃=fingerprint，终态=NULL
        sa.Column("asset_id", sa.BigInteger),
        sa.Column("alert_type", sa.String(64), nullable=False),
        sa.Column("environment", sa.String(64)),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("first_triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trigger_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("jitter_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("recovery_confirm_window_s", sa.Integer, nullable=False, server_default="300"),
        sa.Column("recovery_received_at", sa.DateTime(timezone=True)),
        sa.Column("recovery_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("recovered_at", sa.DateTime(timezone=True)),
        sa.Column("recovered_reason", sa.String(16)),          # RECOVERY_MSG/TIMEOUT/MANUAL
        sa.Column("no_recovery_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("incident_id", sa.BigInteger),
        sa.Column("merged_into_episode_id", sa.BigInteger),
        sa.Column("group_fields_json", sa.JSON),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_alert_episode_public_id"),
        sa.UniqueConstraint("open_key", name="ux_alert_episode_open_key"),
        schema="public",
    )
    op.create_index(
        "ix_alert_episode_source_fingerprint", "alert_episode",
        ["source_id", "fingerprint"], schema="public",
    )
    op.create_index("ix_alert_episode_status", "alert_episode", ["status"], schema="public")

    # 4.3b delivery_processing（领域待办；delivery 唯一=主键）
    op.create_table(
        "delivery_processing",
        sa.Column("delivery_id", sa.BigInteger, primary_key=True),
        sa.Column("processing_state", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("episode_id", sa.BigInteger),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text),
        sa.Column("locked_by", sa.String(128)),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(
            ["delivery_id"], ["alert_delivery.delivery_id"], name="fk_delivery_processing_delivery",
        ),
        schema="public",
    )
    op.create_index(
        "ix_delivery_processing_state", "delivery_processing",
        ["processing_state", "next_retry_at"], schema="public",
    )


def downgrade() -> None:
    op.drop_index("ix_delivery_processing_state", table_name="delivery_processing", schema="public")
    op.drop_table("delivery_processing", schema="public")
    op.drop_index("ix_alert_episode_status", table_name="alert_episode", schema="public")
    op.drop_index("ix_alert_episode_source_fingerprint", table_name="alert_episode", schema="public")
    op.drop_table("alert_episode", schema="public")
    op.drop_index("ix_alert_receive_log_source_time", table_name="alert_receive_log", schema="public")
    op.drop_table("alert_receive_log", schema="public")
    op.drop_index("ix_alert_delivery_source_captured", table_name="alert_delivery", schema="public")
    op.drop_index("ix_alert_delivery_created_at", table_name="alert_delivery", schema="public")
    op.drop_table("alert_delivery", schema="public")
    op.drop_table("alert_source_contract", schema="public")
    op.drop_table("alert_source", schema="public")
