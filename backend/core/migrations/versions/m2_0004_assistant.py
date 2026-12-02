"""M2-AC-01 迁移：assistant_config（06 §2.1、07 §2.0、方案 §6.6）。

assistant_config（A 档）：智能体编制草稿；能力→路由映射、知识集数据范围、
工具开关与提示模板引用；发布经 release 机制 release_record(object_type=ASSISTANT)
生成不可变快照，活动指针（release_active_pointer）投影"线上用哪个版本"，
本表 status 只记 DRAFT/PUBLISHED 编辑生命周期（P1-11 口径：ACTIVE/SUPERSEDED
是指针投影，不落本列）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m2_0004_assistant"
down_revision = "m2_0003_knowledge_embedding_col"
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
        "assistant_config",
        sa.Column("config_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),        # unique（编制名）
        sa.Column("capability_routes_json", sa.JSON, nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("knowledge_set_ids", sa.ARRAY(sa.BigInteger), nullable=False, server_default=sa.text("ARRAY[]::bigint[]")),
        sa.Column("tool_enabled_json", sa.JSON, nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("prompt_template_ref", sa.String(128)),          # 可空：prompt_version 引用
        sa.Column("status", sa.String(16), nullable=False, server_default="DRAFT"),  # DRAFT/PUBLISHED
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_assistant_config_public_id"),
        sa.UniqueConstraint("name", name="ux_assistant_config_name"),
    )


def downgrade() -> None:
    op.drop_table("assistant_config")
