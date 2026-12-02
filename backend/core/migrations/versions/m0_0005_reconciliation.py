"""M0-TK-06 对账迁移：reconciliation_record（人工对账留痕 + 并发唯一裁决）。

- 两值班员并发对账同一目标同一 expected_revision：唯一约束
  ux_reconciliation_target(target_type, target_id, expected_revision)
  保证仅第一份生效，后到者插入冲突 → 服务层转 COMMON-1409（提示重新加载）。
- expected_revision 为 CAS 依据快照，本身可重复出现于不同 target。
06 §1 两库通用规则：IDENTITY 主键、timestamptz、审计双列。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0_0005_reconciliation"
down_revision = "m0_0004_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reconciliation_record",
        sa.Column("reconcile_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("target_type", sa.String(16), nullable=False),   # JOB / OUTBOX
        sa.Column("target_id", sa.BigInteger, nullable=False),
        sa.Column("conclusion", sa.String(16), nullable=False),    # CONFIRMED/RETRY/ABANDONED
        sa.Column("basis", sa.Text, nullable=False),               # 对账依据（必填）
        sa.Column("external_ref", sa.String(128)),
        sa.Column("reconciled_by", sa.String(64), nullable=False),
        sa.Column("expected_revision", sa.BigInteger, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
        sa.UniqueConstraint(
            "target_type", "target_id", "expected_revision",
            name="ux_reconciliation_target",
        ),
        schema="public",
    )
    op.create_index(
        "ix_reconciliation_target", "reconciliation_record",
        ["target_type", "target_id"], schema="public",
    )


def downgrade() -> None:
    op.drop_index("ix_reconciliation_target", table_name="reconciliation_record", schema="public")
    op.drop_table("reconciliation_record", schema="public")
