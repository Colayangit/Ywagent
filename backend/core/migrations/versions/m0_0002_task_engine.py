"""M0-TK-01 任务引擎迁移：job_attempt / outbox + job 补列（06 §13.1/§13.2/§13.2a）。

- job_attempt：每次领取一行（04 §1 动作"写 job_attempt"）。
- outbox：TaskEngine 通用外部投递表（purpose=TICKET/NOTIFY/VECTOR_PURGE），
  UX(operation_key) 幂等，ix(status, next_attempt_at) 扫描。
- job 补 v1.4 字段：queue/payload_json/result_json/may_have_side_effect/
  started_at/finished_at/submitted_by/cancel_reason/reconciliation_*/request_id。

06 §1 两库通用规则：IDENTITY 主键、timestamptz、审计四列、普通唯一约束
（多 NULL 不阻挡，operation_key 非空场景由应用层 DO NOTHING 幂等兜底）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0_0002_task_engine"
down_revision = "m0_0001_baseline"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    op.create_table(
        "job_attempt",
        sa.Column("attempt_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("job_id", sa.BigInteger, nullable=False),
        sa.Column("attempt_no", sa.Integer, nullable=False),
        sa.Column("worker_id", sa.String(128)),
        sa.Column("execution_token", sa.BigInteger),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(16)),  # OK / RETRY / FAIL / LOST_LEASE
        sa.Column("error_summary", sa.Text),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["job_id"], ["job.job_id"], name="fk_job_attempt_job"),
        schema="public",
    )
    op.create_index("ix_job_attempt_job_id", "job_attempt", ["job_id"], schema="public")

    op.create_table(
        "outbox",
        sa.Column("outbox_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),  # TICKET/NOTIFY/VECTOR_PURGE
        sa.Column("operation_key", sa.String(320), nullable=False),
        sa.Column("destination", sa.String(128)),
        sa.Column("payload_json", sa.JSON),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="8"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("sent_timeout_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text),
        sa.Column("external_ref", sa.String(128)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("reconcile_suggestion_json", sa.JSON),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_outbox_public_id"),
        sa.UniqueConstraint("operation_key", name="ux_outbox_operation_key"),
        schema="public",
    )
    op.create_index("ix_outbox_status_next_attempt_at", "outbox", ["status", "next_attempt_at"], schema="public")
    op.create_index("ix_outbox_status_sent_timeout_at", "outbox", ["status", "sent_timeout_at"], schema="public")

    # job 补列（v1.4 字段全量，06 §13.1）
    for col in (
        sa.Column("queue", sa.String(32)),
        sa.Column("payload_json", sa.JSON),
        sa.Column("result_json", sa.JSON),
        sa.Column("may_have_side_effect", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("submitted_by", sa.String(64), server_default="system"),
        sa.Column("cancel_reason", sa.String(256)),
        sa.Column("request_id", sa.String(64)),
        sa.Column("reconciliation_result", sa.String(16)),
        sa.Column("reconciliation_basis", sa.Text),
        sa.Column("reconciliation_ext_ref", sa.String(128)),
        sa.Column("reconciled_at", sa.DateTime(timezone=True)),
        sa.Column("reconciled_by", sa.String(64)),
        sa.Column("reconcile_suggestion_json", sa.JSON),
    ):
        op.add_column("job", col, schema="public")
    op.create_index("ix_job_queue_status", "job", ["queue", "status"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_job_queue_status", table_name="job", schema="public")
    for name in (
        "reconcile_suggestion_json", "reconciled_by", "reconciled_at", "reconciliation_ext_ref",
        "reconciliation_basis", "reconciliation_result", "request_id", "cancel_reason",
        "submitted_by", "finished_at", "started_at", "may_have_side_effect",
        "result_json", "payload_json", "queue",
    ):
        op.drop_column("job", name, schema="public")
    op.drop_index("ix_outbox_status_sent_timeout_at", table_name="outbox", schema="public")
    op.drop_index("ix_outbox_status_next_attempt_at", table_name="outbox", schema="public")
    op.drop_table("outbox", schema="public")
    op.drop_index("ix_job_attempt_job_id", table_name="job_attempt", schema="public")
    op.drop_table("job_attempt", schema="public")
