"""M0-MG-01 模型网关迁移：model_provider / model_config / model_route /
prompt_version / usage_log（06 §12；任务卡 M0-MG 口径）。

- 可空激活键口径（06 §1.1 R1）：model_route.route_key NULL = 平台默认路由，
  金仓/PG 内核唯一索引允许多个 NULL，故 ux_model_route_cap_key_priority
  直接建在 (capability, route_key, priority) 上——同一 capability+priority 可挂
  多条平台默认路由（NULL 不冲突），显式 route_key 则强唯一。
- usage_log 为追加写计量表（06 §12.5）：仅 created_at/created_by，无 updated_*。
- api_key 密文列 LargeBinary（AES-256-GCM nonce12+ct，与 credential 同构）；
  credential_id 引用 public.credential，FK 用原生 SQL（金仓方言差异，见 m0_0003）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0_0004_model"
down_revision = "m0_0003_identity"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # ---- model_provider（06 §12.1）----
    op.create_table(
        "model_provider",
        sa.Column("provider_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("base_url", sa.String(512), nullable=False),
        sa.Column("credential_id", sa.BigInteger),                       # 引用 credential（二选一）
        sa.Column("api_key_cipher", sa.LargeBinary),                     # 或直接密文列（二选一）
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("name", name="ux_model_provider_name"),
        schema="public",
    )

    # ---- model_config（06 §12.2）----
    op.create_table(
        "model_config",
        sa.Column("config_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("provider_id", sa.BigInteger, nullable=False),
        sa.Column("model_name", sa.String(256), nullable=False),
        sa.Column("capability", sa.String(16), nullable=False),  # CHAT/EMBEDDING/RERANK
        sa.Column("max_tokens", sa.Integer),
        sa.Column("temperature", sa.Numeric(4, 2)),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("provider_id", "model_name", "capability", name="ux_model_config_triple"),
        schema="public",
    )
    op.execute("ALTER TABLE public.model_config ADD CONSTRAINT fk_model_config_provider "
               "FOREIGN KEY (provider_id) REFERENCES public.model_provider (provider_id)")

    # ---- model_route（06 §12.3；可空激活键口径见文件头）----
    op.create_table(
        "model_route",
        sa.Column("route_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("capability", sa.String(16), nullable=False),
        sa.Column("route_key", sa.String(64)),               # NULL=平台默认
        sa.Column("config_id", sa.BigInteger, nullable=False),
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("capability", "route_key", "priority", name="ux_model_route_cap_key_priority"),
        schema="public",
    )
    op.execute("ALTER TABLE public.model_route ADD CONSTRAINT fk_model_route_config "
               "FOREIGN KEY (config_id) REFERENCES public.model_config (config_id)")
    op.create_index("ix_model_route_cap_key", "model_route", ["capability", "route_key"], schema="public")

    # ---- prompt_version（06 §12.4）----
    op.create_table(
        "prompt_version",
        sa.Column("prompt_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("template", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("name", "version", name="ux_prompt_version_name_ver"),
        schema="public",
    )

    # ---- usage_log（06 §12.5：追加写计量）----
    op.create_table(
        "usage_log",
        sa.Column("log_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("config_id", sa.BigInteger),
        sa.Column("capability", sa.String(16), nullable=False),
        sa.Column("prompt_tokens", sa.Integer),
        sa.Column("completion_tokens", sa.Integer),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("estimated", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("request_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        schema="public",
    )
    op.execute("ALTER TABLE public.usage_log ADD CONSTRAINT fk_usage_log_config "
               "FOREIGN KEY (config_id) REFERENCES public.model_config (config_id)")
    op.create_index("ix_usage_log_created", "usage_log", ["created_at"], schema="public")
    op.create_index("ix_usage_log_config_created", "usage_log", ["config_id", "created_at"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_usage_log_config_created", table_name="usage_log", schema="public")
    op.drop_index("ix_usage_log_created", table_name="usage_log", schema="public")
    op.execute("ALTER TABLE public.usage_log DROP CONSTRAINT fk_usage_log_config")
    op.drop_table("usage_log", schema="public")
    op.drop_table("prompt_version", schema="public")
    op.drop_index("ix_model_route_cap_key", table_name="model_route", schema="public")
    op.execute("ALTER TABLE public.model_route DROP CONSTRAINT fk_model_route_config")
    op.drop_table("model_route", schema="public")
    op.execute("ALTER TABLE public.model_config DROP CONSTRAINT fk_model_config_provider")
    op.drop_table("model_config", schema="public")
    op.drop_table("model_provider", schema="public")
