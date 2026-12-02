"""M2-KN-01 知识域迁移（06 §8；任务卡 v1.4 压缩状态机口径）。

- knowledge_document（A 档，06 §8.1）：文档主体；current_version_id 指向
  活动版本；案例入库（CASE）字段收口在 content_json。
- document_version（06 §8.2，任务卡压缩口径）：status 采用压缩状态机
  UPLOADED/PARSING/CHUNKING/INDEXING/PUBLISHED/FAILED/MANUAL_REVIEW/DEPRECATED，
  process_step 记 PROCESSING 所处阶段（PARSE/CHUNK/INDEX，重跑起点）；
  active_document_id 可空激活键保证每文档至多一个活动版本（06 §8.1 R1）。
- chunk（06 §8.3，任务卡列名）：seq 对应文档 chunk_no；parent_chunk_id
  可空（父子段）；chunk_term 改为独立子表（06 §8.3a，v1.4 删 exact_terms）。
- chunk_term（06 §8.3a，C 档）：PK(chunk_id, term)，精确匹配通道入口。
- knowledge_set（A 档，06 §8.4，任务卡口径）：name unique；
  retriever_config_json 收口检索策略（v1.4 retrieval_policy_json 同义收口）。
- knowledge_set_member（06 §8.5，任务卡口径）：member 挂 document_version_id
  （任务卡 v1.4 口径）；移除=置 REMOVED，仅失效 membership。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m2_0002_knowledge"
down_revision = "m2_0001_agent_tables"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # ── 06 §8.1 knowledge_document（A 档）──────────────────────────────
    op.create_table(
        "knowledge_document",
        sa.Column("doc_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("doc_type", sa.String(16), nullable=False),     # PDF/WORD/EXCEL/HTML/MD/WIKI/CASE
        sa.Column("source", sa.String(16), nullable=False),       # UPLOAD/WIKI_SYNC/CASE_REVIEW
        sa.Column("owner_org", sa.String(128)),
        sa.Column("current_version_id", sa.BigInteger),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),  # ACTIVE/DISABLED
        sa.Column("environments_json", sa.JSON),
        sa.Column("content_json", sa.JSON),                       # 案例入库字段（现象/环境/根因/动作/结果）
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_knowledge_document_public_id"),
    )
    op.create_index("ix_knowledge_document_status", "knowledge_document", ["status"])

    # ── 06 §8.2 document_version（压缩状态机 + step）───────────────────
    op.create_table(
        "document_version",
        sa.Column("doc_version_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("document_id", sa.BigInteger, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("minio_key", sa.String(256)),
        sa.Column("file_hash", sa.String(64)),
        # UPLOADED/PARSING/CHUNKING/INDEXING/PUBLISHED/FAILED/MANUAL_REVIEW/DEPRECATED
        sa.Column("status", sa.String(24), nullable=False, server_default="UPLOADED"),
        sa.Column("process_step", sa.String(8)),                  # PARSE/CHUNK/INDEX（重跑起点）
        sa.Column("parse_meta_json", sa.JSON),
        sa.Column("active_document_id", sa.BigInteger),           # 可空激活键（06 §8.1 R1）
        sa.Column("index_vector_ok", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("index_keyword_ok", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("error_summary", sa.Text),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("deprecated_at", sa.DateTime(timezone=True)),
        sa.Column("deprecate_reason", sa.String(32)),             # DELISTED/SUPERSEDED/WIKI_DELETED
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_document_version_public_id"),
        sa.UniqueConstraint("document_id", "version", name="ux_document_version_doc_ver"),
        sa.UniqueConstraint("active_document_id", name="ux_document_version_active"),
        sa.ForeignKeyConstraint(["document_id"], ["knowledge_document.doc_id"],
                                name="fk_document_version_document"),
    )
    op.create_index("ix_document_version_status", "document_version", ["status"])

    # ── 06 §8.3 chunk ──────────────────────────────────────────────────
    op.create_table(
        "chunk",
        sa.Column("chunk_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("document_version_id", sa.BigInteger, nullable=False),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("parent_chunk_id", sa.BigInteger),              # 可空（父子段）
        sa.Column("section_path", sa.String(256)),
        sa.Column("page_no", sa.Integer),
        sa.Column("lexemes", sa.Text),                            # jieba 预分词（全文索引用）
        sa.Column("vector_state", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("token_count", sa.Integer),
        sa.Column("index_version", sa.String(32)),
        sa.Column("embedding_collection", sa.String(64)),         # emb_{model_config_id}_v{dim}
        *_AUDIT_COLS,
        sa.UniqueConstraint("document_version_id", "seq", name="ux_chunk_docver_seq"),
        sa.ForeignKeyConstraint(["document_version_id"], ["document_version.doc_version_id"],
                                name="fk_chunk_doc_version"),
    )
    op.create_index("ix_chunk_vector_state", "chunk", ["vector_state"])

    # ── 06 §8.3a chunk_term（C 档）─────────────────────────────────────
    op.create_table(
        "chunk_term",
        sa.Column("chunk_id", sa.BigInteger, nullable=False),
        sa.Column("term", sa.String(256), nullable=False),
        sa.Column("term_kind", sa.String(16), nullable=False, server_default="OTHER"),
        sa.PrimaryKeyConstraint("chunk_id", "term", name="pk_chunk_term"),
        sa.ForeignKeyConstraint(["chunk_id"], ["chunk.chunk_id"], name="fk_chunk_term_chunk"),
    )
    op.create_index("ix_chunk_term_term", "chunk_term", ["term"])

    # ── 06 §8.4 knowledge_set（A 档）───────────────────────────────────
    op.create_table(
        "knowledge_set",
        sa.Column("ks_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("retriever_config_json", sa.JSON),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_knowledge_set_public_id"),
        sa.UniqueConstraint("name", name="ux_knowledge_set_name"),
    )

    # ── 06 §8.5 knowledge_set_member（任务卡：挂 document_version_id）──
    op.create_table(
        "knowledge_set_member",
        sa.Column("member_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("ks_id", sa.BigInteger, nullable=False),
        sa.Column("document_version_id", sa.BigInteger, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),  # ACTIVE/REMOVED
        *_AUDIT_COLS,
        sa.UniqueConstraint("ks_id", "document_version_id", name="ux_ks_member"),
        sa.ForeignKeyConstraint(["ks_id"], ["knowledge_set.ks_id"], name="fk_ks_member_ks"),
        sa.ForeignKeyConstraint(["document_version_id"], ["document_version.doc_version_id"],
                                name="fk_ks_member_doc_version"),
    )
    op.create_index("ix_ks_member_ks", "knowledge_set_member", ["ks_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_ks_member_ks", table_name="knowledge_set_member")
    op.drop_table("knowledge_set_member")
    op.drop_table("knowledge_set")
    op.drop_index("ix_chunk_term_term", table_name="chunk_term")
    op.drop_table("chunk_term")
    op.drop_index("ix_chunk_vector_state", table_name="chunk")
    op.drop_table("chunk")
    op.drop_index("ix_document_version_status", table_name="document_version")
    op.drop_table("document_version")
    op.drop_index("ix_knowledge_document_status", table_name="knowledge_document")
    op.drop_table("knowledge_document")
