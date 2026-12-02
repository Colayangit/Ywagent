"""M1-RU 规则域迁移：rule_set / rule_version / rule_rule_deps（06 §13.x、任务卡 RU-03）。

- rule_set：规则集（name unique）；release 语义简化（v1.4）：rule_set 版本随 rule_version，
  M1 不建独立 release_record/指针表。
- rule_version：不可变版本体（body_json）；status DRAFT/PUBLISHED/DISABLED（04 §6
  状态机的 M1 子集：评审流 M3 落地，M1 YAML 导入直达发布）；unique(rule_set_id, version)。
- rule_rule_deps：规则间依赖边（DAG 检测数据来源；编译期校验，循环 → RULE-1003）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0004_rules"
down_revision = "m1_0003_metric_ds"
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
        "rule_set",
        sa.Column("rule_set_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(256)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("name", name="ux_rule_set_name"),
        schema="public",
    )

    op.create_table(
        "rule_version",
        sa.Column("rule_version_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("rule_set_id", sa.BigInteger, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),          # 规则编码（如 DB_CONNECTION_PRESSURE）
        sa.Column("body_json", sa.JSON, nullable=False),           # 不可变版本体（发布后禁改）
        sa.Column("status", sa.String(16), nullable=False, server_default="DRAFT"),  # DRAFT/PUBLISHED/DISABLED
        sa.Column("priority", sa.Integer, nullable=False, server_default="100"),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.String(64)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),   # CAS
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["rule_set_id"], ["public.rule_set.rule_set_id"],
                                name="fk_rule_version_set"),
        sa.UniqueConstraint("rule_set_id", "version", name="ux_rule_version_set_ver"),
        schema="public",
    )
    op.create_index("ix_rule_version_code", "rule_version", ["code"], schema="public")

    op.create_table(
        "rule_rule_deps",
        sa.Column("rule_version_id", sa.BigInteger, primary_key=True),
        sa.Column("depends_on_rule_version_id", sa.BigInteger, primary_key=True),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["rule_version_id"], ["public.rule_version.rule_version_id"],
                                name="fk_rule_deps_rv"),
        sa.ForeignKeyConstraint(["depends_on_rule_version_id"],
                                ["public.rule_version.rule_version_id"],
                                name="fk_rule_deps_dep"),
        sa.CheckConstraint(
            "rule_version_id <> depends_on_rule_version_id",
            name="ck_rule_deps_no_self",
        ),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("rule_rule_deps", schema="public")
    op.drop_index("ix_rule_version_code", table_name="rule_version", schema="public")
    op.drop_table("rule_version", schema="public")
    op.drop_table("rule_set", schema="public")
