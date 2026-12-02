"""M2-KN-02 迁移补丁：document_version.embedding_collection。

既有环境库 m2_0002 建表时缺该列（版本快照差异）；新库 m2_0002 已含此列，
故用 ADD COLUMN IF NOT EXISTS 幂等补齐（06 §8.2：活动集合名，VECTOR_PURGE
定位 Milvus 集合）。
"""

from __future__ import annotations

from alembic import op

revision = "m2_0003_knowledge_embedding_col"
down_revision = "m2_0002_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE document_version "
        "ADD COLUMN IF NOT EXISTS embedding_collection VARCHAR(64)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE document_version DROP COLUMN IF EXISTS embedding_collection")
