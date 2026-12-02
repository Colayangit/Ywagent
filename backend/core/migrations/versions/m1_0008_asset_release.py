"""M1-AS-01/02/03 + M1-RL-01 资产/图谱/发布域迁移
（06 §9、06 §10、04 §7、方案 §4.1~4.3）。

- release_record（A 档）：不可变发布快照；status READY/PUBLISHED/SUPERSEDED，
  ACTIVE/SUPERSEDED 投影由 release_active_pointer 表达（P1-11），本列只记生命周期。
- release_active_pointer（A 档）：object_type+object_ref 唯一，活动版本唯一权威指针。
- release_activation_history（B 档）：PUBLISH/ROLLBACK/OFFLINE 每次激活一条，不改历史。
- asset（A 档）：首期六类资产（BusinessSystem/Application/Service/Host/
  DatabaseInstance/Middleware）；UX(source_type, external_key, environment) 映射唯一键；
  managed_by/located_in 为属性列（方案 §4.1 勘误 11，不建边）；build_id 当前图谱引用。
- asset_alias（B 档）：跨源别名 UX(alias, source_type)。
- asset_match_pending（B 档）：MULTI/ZERO 待人工绑定队列（方案 §4.2）。
- graph_build（A 档）：构建批次状态机 04 §7（BUILDING/VALIDATING/READY/FAILED/
  ABORTED/PURGING/PURGED）；ACTIVE/SUPERSEDED 是 release_active_pointer 投影不落本列。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0008_asset_release"
down_revision = "m1_0007_probes"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # ── 06 §10.1 release_record（A 档）──────────────────────────────────
    op.create_table(
        "release_record",
        sa.Column("release_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32)),
        sa.Column("object_type", sa.String(24), nullable=False),   # GRAPH/RULE/ASSISTANT
        sa.Column("object_ref", sa.String(128), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("snapshot_json", sa.JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="READY"),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.String(64)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_release_record_public_id"),
        sa.UniqueConstraint("object_type", "object_ref", "version",
                            name="ux_release_record_obj_ver"),
        schema="public",
    )
    op.create_index("ix_release_record_obj", "release_record",
                    ["object_type", "object_ref"], schema="public")
    op.create_index("ix_release_record_status", "release_record", ["status"], schema="public")

    # ── 06 §10.3 release_active_pointer（A 档，活动版本唯一权威指针）────
    op.create_table(
        "release_active_pointer",
        sa.Column("pointer_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("object_type", sa.String(24), nullable=False),
        sa.Column("object_ref", sa.String(128), nullable=False),
        sa.Column("release_id", sa.BigInteger, nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("object_type", "object_ref", name="ux_release_pointer_obj"),
        sa.ForeignKeyConstraint(["release_id"], ["public.release_record.release_id"],
                                name="fk_release_pointer_release"),
        schema="public",
    )

    # ── 06 §10.2 release_activation_history（B 档，只增不改）────────────
    op.create_table(
        "release_activation_history",
        sa.Column("activation_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("object_type", sa.String(24), nullable=False),
        sa.Column("object_ref", sa.String(128), nullable=False),
        sa.Column("release_id", sa.BigInteger, nullable=False),
        sa.Column("operation_type", sa.String(16), nullable=False),  # PUBLISH/ROLLBACK/OFFLINE
        sa.Column("operator", sa.String(64), nullable=False, server_default="system"),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_release_activation_public_id"),
        sa.ForeignKeyConstraint(["release_id"], ["public.release_record.release_id"],
                                name="fk_release_activation_release"),
        schema="public",
    )
    op.create_index("ix_release_activation_obj", "release_activation_history",
                    ["object_type", "object_ref", "activated_at"], schema="public")
    op.create_index("ix_release_activation_release", "release_activation_history",
                    ["release_id"], schema="public")

    # ── 06 §9.1 asset（A 档，首期六类）─────────────────────────────────
    op.create_table(
        "asset",
        sa.Column("asset_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),    # 首期六类（方案 §4.1）
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("environment", sa.String(64), nullable=False, server_default="default"),
        sa.Column("business", sa.String(128)),
        sa.Column("source_type", sa.String(64), nullable=False),   # cmdb/probe/manual/...
        sa.Column("external_key", sa.String(256), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("managed_by", sa.String(128)),                   # 属性列（不建边）
        sa.Column("located_in", sa.String(128)),                   # 属性列（不建边）
        sa.Column("build_id", sa.BigInteger),                      # 当前图谱批次引用
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_asset_public_id"),
        sa.UniqueConstraint("source_type", "external_key", "environment",
                            name="ux_asset_source_ext_env"),
        schema="public",
    )
    op.create_index("ix_asset_type_env", "asset", ["asset_type", "environment"], schema="public")
    op.create_index("ix_asset_status", "asset", ["status"], schema="public")

    # ── 06 §9.2 asset_alias（B 档，跨源别名）───────────────────────────
    op.create_table(
        "asset_alias",
        sa.Column("alias_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("asset_id", sa.BigInteger, nullable=False),
        sa.Column("alias", sa.String(256), nullable=False),
        sa.Column("source_type", sa.String(64), nullable=False),
        *_AUDIT_COLS,
        sa.UniqueConstraint("alias", "source_type", name="ux_asset_alias_alias_source"),
        sa.ForeignKeyConstraint(["asset_id"], ["public.asset.asset_id"],
                                name="fk_asset_alias_asset"),
        schema="public",
    )
    op.create_index("ix_asset_alias_asset", "asset_alias", ["asset_id"], schema="public")

    # ── 06 §9.3 asset_match_pending（B 档，MULTI/ZERO 待绑定）──────────
    op.create_table(
        "asset_match_pending",
        sa.Column("pending_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("source_type", sa.String(64), nullable=False),
        sa.Column("external_key", sa.String(256), nullable=False),
        sa.Column("environment", sa.String(64), nullable=False, server_default="default"),
        sa.Column("raw_json", sa.JSON),
        sa.Column("reason", sa.String(8), nullable=False),          # MULTI/ZERO
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("resolved_asset_id", sa.BigInteger),
        # created_at 由公共审计列提供（06 §1 A 档审计四列）
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["resolved_asset_id"], ["public.asset.asset_id"],
                                name="fk_asset_pending_asset"),
        schema="public",
    )
    op.create_index("ix_asset_pending_status", "asset_match_pending", ["status"], schema="public")

    # ── 06 §9.4 graph_build（A 档，04 §7 状态机）───────────────────────
    op.create_table(
        "graph_build",
        sa.Column("build_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False, server_default="BUILDING"),
        # BUILDING/VALIDATING/READY/FAILED/ABORTED/PURGING/PURGED（04 §7）
        sa.Column("node_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("edge_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("validate_report_json", sa.JSON),
        sa.Column("orphan_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("source_snapshot_id", sa.String(64)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_graph_build_public_id"),
        sa.UniqueConstraint("biz_no", name="ux_graph_build_biz_no"),
        schema="public",
    )
    op.create_index("ix_graph_build_status", "graph_build", ["status"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_graph_build_status", table_name="graph_build", schema="public")
    op.drop_table("graph_build", schema="public")
    op.drop_index("ix_asset_pending_status", table_name="asset_match_pending", schema="public")
    op.drop_table("asset_match_pending", schema="public")
    op.drop_index("ix_asset_alias_asset", table_name="asset_alias", schema="public")
    op.drop_table("asset_alias", schema="public")
    op.drop_index("ix_asset_status", table_name="asset", schema="public")
    op.drop_index("ix_asset_type_env", table_name="asset", schema="public")
    op.drop_table("asset", schema="public")
    op.drop_index("ix_release_activation_release", table_name="release_activation_history", schema="public")
    op.drop_index("ix_release_activation_obj", table_name="release_activation_history", schema="public")
    op.drop_table("release_activation_history", schema="public")
    op.drop_table("release_active_pointer", schema="public")
    op.drop_index("ix_release_record_status", table_name="release_record", schema="public")
    op.drop_index("ix_release_record_obj", table_name="release_record", schema="public")
    op.drop_table("release_record", schema="public")
