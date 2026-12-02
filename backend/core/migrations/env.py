"""Alembic 迁移环境（06 §18：全项目唯一迁移目录；alembic.ini script_location 指向本目录）。

骨架可运行：target_metadata 占位为 None（模型落地后替换为 Base.metadata）。
DSN 优先级：环境变量 OPS_DB_DSN > alembic.ini sqlalchemy.url。
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig

from alembic import context

# 保证 backend 包可导入（本目录为 backend/core/migrations）
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# target_metadata：模型 Base.metadata（骨架占位 None）
target_metadata = None

# DSN：OPS_DB_DSN 优先
db_dsn = os.environ.get("OPS_DB_DSN", config.get_main_option("sqlalchemy.url") or "")
if db_dsn.startswith("kingbase"):
    # 金仓方言注册（附录 A.1）：version 串解析修复须先于 create_engine
    import backend.shared.persistence.dialects.kingbase.dialect  # noqa: F401
if db_dsn:
    config.set_main_option("sqlalchemy.url", db_dsn)


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    from sqlalchemy import create_engine

    url = config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError("未配置 OPS_DB_DSN 且 alembic.ini sqlalchemy.url 为空")
    connectable = create_engine(url)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
