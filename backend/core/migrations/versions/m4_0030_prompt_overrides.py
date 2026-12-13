"""M4-83 智能体提示词口径可配：assistant_config.prompt_overrides_json。

- 五个槽位：decisionRole / continuationRole / composeDialog / composeQa / composeReport；
- 空槽位 = 代码内置默认；协议骨架（JSON Schema、工具白名单、隔离规则）不受影响；
- 发布时随快照冻结，回滚随版本恢复。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m4_0030_prompt_overrides"
down_revision = "m4_0029_graph_webhook"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assistant_config",
        sa.Column("prompt_overrides_json", sa.JSON, nullable=False,
                  server_default=sa.text("'{}'::json")))


def downgrade() -> None:
    op.drop_column("assistant_config", "prompt_overrides_json")
