"""M4-82 图谱推送接入配置：graph_webhook_source（每个上游一种格式映射）。

- 一条记录 = 一个推送接入配置：独立令牌 + 任意 JSON 载荷的行提取与字段映射；
- 上游零改造：按自己的原生格式推送，平台按配置映射成图谱规格；
- downgrade 只删表，不影响已发布的图谱批次。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m4_0029_graph_webhook"
down_revision = "m4_0028_admin_scope"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
              server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
              server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    op.create_table(
        "graph_webhook_source",
        sa.Column("webhook_source_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False, unique=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("token", sa.String(128), nullable=False),
        sa.Column("mapping_json", sa.JSON, nullable=False,
                  server_default=sa.text("'{}'::json")),
        sa.Column("last_payload_json", sa.JSON),
        sa.Column("publish", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *[c for c in _AUDIT_COLS],
    )


def downgrade() -> None:
    op.drop_table("graph_webhook_source")
