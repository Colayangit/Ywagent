"""M1-IN-01 事件域迁移：incident / incident_alert / review_record（06 §2/§5.1/§5.2/§5.6）。

- incident（A 档可变聚合根）：biz_no 经 shared biz_no_seq 分配（前缀 INC）；
  并发归并走可空激活键 cluster_fingerprint（06 §1.1 R1）：ACTIVE/RECOVERING
  时 = 簇指纹，RECOVERED/CLOSED/MERGED 同一 UPDATE 置 NULL；普通 UX，
  不建部分唯一索引。
- merged_into_incident_id：自引用物理 FK（同表成对）；build_id 引用 graph_build
  按跨生命周期逻辑引用（06 §1：图谱表归属 C 负责人，M1 不建物理 FK）。
- incident_alert（C 档成员关系）：UX(incident_id, alert_episode_id)；
  episode 的引用按 06 §4 模型注释口径建物理 FK（同库成对表）。
- review_record（B 档追加写）：复核结论同事务写，带 expected_revision 乐观锁校验。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0002_incident"
down_revision = "m1_0001_alert"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # 5.1 incident（A 档）
    op.create_table(
        "incident",
        sa.Column("incident_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        # ACTIVE / RECOVERING / RECOVERED / CLOSED / MERGED（04 §4）
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("evidence_revision", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("review_status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("business", sa.String(64)),
        sa.Column("environment", sa.String(64)),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("cluster_fingerprint", sa.String(64)),     # 可空激活键：活跃=簇指纹，终态=NULL
        sa.Column("recovery_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("first_alert_at", sa.DateTime(timezone=True)),
        sa.Column("recovered_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("merged_into_incident_id", sa.BigInteger),
        sa.Column("build_id", sa.BigInteger),                # 逻辑引用 graph_build（06 §1）
        sa.Column("latest_analysis_version", sa.Integer, nullable=False, server_default="0"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_incident_public_id"),
        sa.UniqueConstraint("biz_no", name="ux_incident_biz_no"),
        sa.UniqueConstraint("cluster_fingerprint", name="ux_incident_cluster_fingerprint"),
        sa.ForeignKeyConstraint(
            ["merged_into_incident_id"], ["incident.incident_id"],
            name="fk_incident_merged_into", use_alter=True, ondelete="SET NULL",
        ),
        schema="public",
    )
    op.create_index("ix_incident_status_first_alert", "incident", ["status", "first_alert_at"], schema="public")
    op.create_index("ix_incident_business", "incident", ["business"], schema="public")

    # 5.2 incident_alert（C 档成员关系）
    op.create_table(
        "incident_alert",
        sa.Column("incident_alert_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("incident_id", sa.BigInteger, nullable=False),
        sa.Column("alert_episode_id", sa.BigInteger, nullable=False),
        sa.Column("delivery_id", sa.BigInteger),
        sa.Column("role", sa.String(16), nullable=False),      # ANCHOR/SYMPTOM/DERIVED
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("linked_by", sa.String(16), nullable=False, server_default="SYSTEM"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.UniqueConstraint("incident_id", "alert_episode_id", name="ux_incident_alert_pair"),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["incident.incident_id"], name="fk_incident_alert_incident", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["alert_episode_id"], ["alert_episode.episode_id"], name="fk_incident_alert_episode",
        ),
        schema="public",
    )
    op.create_index("ix_incident_alert_episode", "incident_alert", ["alert_episode_id"], schema="public")

    # 5.6 review_record（B 档追加写）
    op.create_table(
        "review_record",
        sa.Column("review_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("incident_id", sa.BigInteger, nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("actual_root_cause", sa.Text, nullable=False),
        sa.Column("cause_code", sa.String(64)),
        sa.Column("basis", sa.Text),
        sa.Column("disposal_result", sa.Text),
        sa.Column("expected_revision", sa.BigInteger, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["incident.incident_id"], name="fk_review_record_incident", ondelete="CASCADE",
        ),
        schema="public",
    )
    op.create_index("ix_review_record_incident", "review_record", ["incident_id", "created_at"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_review_record_incident", table_name="review_record", schema="public")
    op.drop_table("review_record", schema="public")
    op.drop_index("ix_incident_alert_episode", table_name="incident_alert", schema="public")
    op.drop_table("incident_alert", schema="public")
    op.drop_index("ix_incident_business", table_name="incident", schema="public")
    op.drop_index("ix_incident_status_first_alert", table_name="incident", schema="public")
    op.drop_table("incident", schema="public")
