"""M1-AL-06 探针域迁移：probe / probe_credential / probe_report / probe_upgrade_history
（06 §11、04 §10）。

- probe（A 档）：探针登记与运行状态；status 为 04 §10 状态机
  （PENDING_REGISTER/ACTIVE/OFFLINE/UPGRADING/EXPIRED/REVOKED）；
  consecutive_missed（连续 miss 周期数）与 consecutive_ok（OFFLINE 迟滞恢复
  连续正常心跳计数）支撑 beat probe.offline_scan 判定。
- probe_credential：register_token 一次性凭证为可空激活键（未消费时非 NULL，
  唯一索引允许多 NULL，06 §1.1 R1）；identity_secret 只落 AES-256-GCM 密文
  （复用 identity encrypt_secret/decrypt_secret，库中无明文）。
- probe_report（B 档）：UX(probe_id, seq) 实时/补传共用去重；delivery_id 为
  ALERT/RECOVERY 转标准告警进入 alert_delivery 的回链。
- probe_upgrade_history（B 档）：M4 升级历史，本迁移只建表。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0007_probes"
down_revision = "m1_0006_workorder"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # 11.1 probe（A 档）
    op.create_table(
        "probe",
        sa.Column("probe_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("host_identifier", sa.String(128)),
        sa.Column("host_ip", sa.String(64)),
        sa.Column("arch", sa.String(16)),                # x86_64/aarch64
        sa.Column("agent_version", sa.String(64)),
        sa.Column("install_dir", sa.String(256)),
        sa.Column("collect_dir", sa.String(256)),
        sa.Column("collect_items_json", sa.JSON),
        sa.Column("report_period_s", sa.Integer, nullable=False, server_default="60"),
        sa.Column("heartbeat_period_s", sa.Integer, nullable=False, server_default="30"),
        sa.Column("clock_skew_s", sa.Integer, nullable=False, server_default="120"),
        # 04 §10：PENDING_REGISTER/ACTIVE/OFFLINE/UPGRADING/EXPIRED/REVOKED
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING_REGISTER"),
        sa.Column("credential_id", sa.BigInteger),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("offline_since", sa.DateTime(timezone=True)),
        sa.Column("consecutive_missed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("consecutive_ok", sa.Integer, nullable=False, server_default="0"),
        sa.Column("dropped_count_cumulative", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_probe_public_id"),
        schema="public",
    )
    op.create_index("ix_probe_status", "probe", ["status"], schema="public")

    # 11.2 probe_credential（register_token = 可空激活键）
    op.create_table(
        "probe_credential",
        sa.Column("credential_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("probe_id", sa.BigInteger, nullable=False),
        sa.Column("register_token", sa.String(128)),
        # 一次性凭证哈希（sha256 hex）：消费后 register_token 置 NULL，重放判定仍可回查
        sa.Column("register_token_hash", sa.String(64)),
        sa.Column("identity_secret_cipher", sa.LargeBinary),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("register_token", name="ux_probe_credential_register_token"),
        sa.ForeignKeyConstraint(["probe_id"], ["public.probe.probe_id"],
                                name="fk_probe_credential_probe"),
        schema="public",
    )
    op.create_index("ix_probe_credential_probe", "probe_credential", ["probe_id"], schema="public")

    # 11.3 probe_report（B 档；UX(probe_id, seq)）
    op.create_table(
        "probe_report",
        sa.Column("report_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("probe_id", sa.BigInteger, nullable=False),
        sa.Column("seq", sa.BigInteger, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),   # METRIC/ALERT/RECOVERY/HEARTBEAT
        sa.Column("captured_at", sa.DateTime(timezone=True)),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("payload_json", sa.JSON),
        sa.Column("dedup_result", sa.String(16), nullable=False, server_default="FIRST"),
        sa.Column("backfill_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("batch_no", sa.String(64)),
        sa.Column("delivery_id", sa.BigInteger),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="probe"),
        sa.UniqueConstraint("probe_id", "seq", name="ux_probe_report_probe_seq"),
        sa.ForeignKeyConstraint(["probe_id"], ["public.probe.probe_id"],
                                name="fk_probe_report_probe"),
        schema="public",
    )
    op.create_index("ix_probe_report_probe", "probe_report", ["probe_id"], schema="public")

    # 11.4 probe_upgrade_history（B 档，M4 记录）
    op.create_table(
        "probe_upgrade_history",
        sa.Column("upgrade_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("probe_id", sa.BigInteger, nullable=False),
        sa.Column("from_version", sa.String(64)),
        sa.Column("to_version", sa.String(64)),
        sa.Column("result", sa.String(32)),              # SUCCEEDED/FAILED_ROLLBACK
        sa.Column("detail_json", sa.JSON),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.ForeignKeyConstraint(["probe_id"], ["public.probe.probe_id"],
                                name="fk_probe_upgrade_probe"),
        schema="public",
    )
    op.create_index("ix_probe_upgrade_probe", "probe_upgrade_history", ["probe_id"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_probe_upgrade_probe", table_name="probe_upgrade_history", schema="public")
    op.drop_table("probe_upgrade_history", schema="public")
    op.drop_index("ix_probe_report_probe", table_name="probe_report", schema="public")
    op.drop_table("probe_report", schema="public")
    op.drop_index("ix_probe_credential_probe", table_name="probe_credential", schema="public")
    op.drop_table("probe_credential", schema="public")
    op.drop_index("ix_probe_status", table_name="probe", schema="public")
    op.drop_table("probe", schema="public")
