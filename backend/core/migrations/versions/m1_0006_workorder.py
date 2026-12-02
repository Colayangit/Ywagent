"""M1-WO-01 工单域迁移：ticket_target / work_order / work_order_update（06 §7、04 §9）。

- ticket_target（A 档）：工单通道目标；channel BUILTIN/HTTP（HTTP M4）；
  params_json 承载 severity 映射 / 自动派单策略等；UX(target_code)。
- work_order（A 档）：内置工单主单；biz_no 经 next_biz_no(session,'TCK')；
  **UX(incident_id, ticket_target_id, purpose) 主单唯一键**（并发建单裁决，
  撞键方 SAVEPOINT 回滚后转 APPEND，不报错）；status 为 04 §9 主状态机
  （CREATED/PENDING_ASSIGN/PROCESSING/RESOLVED/CLOSED/CANCELED）；
  external_* 仅记外部系统原值（v1.4：对账状态只放 outbox，M4 启用）。
- work_order_update（B 档）：工单操作流水；operation_key 全局唯一承担
  CREATE/APPEND/CLOSE 幂等（同键重复写是空操作）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0006_workorder"
down_revision = "m1_0005_diagnostics"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # 7.1 ticket_target（A 档）
    op.create_table(
        "ticket_target",
        sa.Column("target_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("target_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False, server_default="BUILTIN"),
        # BUILTIN/HTTP（HTTP 外部工单 M4 经 EgressGuard，本迁移只登记枚举）
        sa.Column("params_json", sa.JSON),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("revision", sa.Integer, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("target_code", name="ux_ticket_target_code"),
        schema="public",
    )

    # 7.2 work_order（A 档）
    op.create_table(
        "work_order",
        sa.Column("work_order_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32), nullable=False),
        sa.Column("incident_id", sa.BigInteger, nullable=False),
        sa.Column("ticket_target_id", sa.BigInteger, nullable=False),
        sa.Column("purpose", sa.String(8), nullable=False, server_default="CREATE"),
        # CREATE/APPEND/CLOSE；主单行 purpose 固定 CREATE（追加/关闭走 update 流水）
        sa.Column("status", sa.String(16), nullable=False, server_default="CREATED"),
        # 04 §9：CREATED/PENDING_ASSIGN/PROCESSING/RESOLVED/CLOSED/CANCELED
        sa.Column("severity", sa.String(16)),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("analysis_run_id", sa.BigInteger),
        sa.Column("analysis_version", sa.Integer),
        sa.Column("payload_json", sa.JSON),          # 资产/时间线/建议步骤/复核入口
        sa.Column("external_status", sa.String(64)),  # 外部系统原值（M4，不参与守卫）
        sa.Column("external_no", sa.String(128)),
        sa.Column("external_synced_at", sa.DateTime(timezone=True)),
        sa.Column("first_alert_at", sa.DateTime(timezone=True)),
        sa.Column("recovered_at", sa.DateTime(timezone=True)),
        sa.Column("biz_recovered_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_work_order_public_id"),
        sa.UniqueConstraint("biz_no", name="ux_work_order_biz_no"),
        sa.UniqueConstraint("incident_id", "ticket_target_id", "purpose",
                            name="ux_work_order_main"),
        sa.ForeignKeyConstraint(["incident_id"], ["public.incident.incident_id"],
                                name="fk_work_order_incident"),
        sa.ForeignKeyConstraint(["ticket_target_id"], ["public.ticket_target.target_id"],
                                name="fk_work_order_ticket_target"),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["public.analysis_run.run_id"],
                                name="fk_work_order_analysis_run"),
        schema="public",
    )
    op.create_index("ix_work_order_incident", "work_order", ["incident_id"], schema="public")
    op.create_index("ix_work_order_status", "work_order", ["status"], schema="public")

    # 7.3 work_order_update（B 档）：operation_key 全局唯一 = 幂等键
    op.create_table(
        "work_order_update",
        sa.Column("update_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("work_order_id", sa.BigInteger, nullable=False),
        sa.Column("operation", sa.String(8), nullable=False),
        # CREATE/APPEND/CLOSE（状态流转另行留痕 audit_log；流水只记三类操作键）
        sa.Column("operation_key", sa.String(320), nullable=False),
        sa.Column("analysis_version", sa.Integer),
        sa.Column("payload_json", sa.JSON),
        *_AUDIT_COLS,
        sa.UniqueConstraint("operation_key", name="ux_work_order_update_operation_key"),
        sa.ForeignKeyConstraint(["work_order_id"], ["public.work_order.work_order_id"],
                                name="fk_work_order_update_order", ondelete="CASCADE"),
        schema="public",
    )
    op.create_index("ix_work_order_update_order", "work_order_update", ["work_order_id"],
                    schema="public")


def downgrade() -> None:
    op.drop_index("ix_work_order_update_order", table_name="work_order_update", schema="public")
    op.drop_table("work_order_update", schema="public")
    op.drop_index("ix_work_order_status", table_name="work_order", schema="public")
    op.drop_index("ix_work_order_incident", table_name="work_order", schema="public")
    op.drop_table("work_order", schema="public")
    op.drop_table("ticket_target", schema="public")
