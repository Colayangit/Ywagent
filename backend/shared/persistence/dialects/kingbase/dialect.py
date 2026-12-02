"""金仓方言（KingbaseES V8R6，PG13 兼容协议）。

用途：DSN `kingbase+psycopg2://...`。核心覆盖 `_get_server_version_info`——
金仓 version() 返回 "KingbaseES ..." 串，SQLAlchemy PG 方言无法解析（bootstrap 直接致命）。
V8R6C9 按 PG13 兼容（附录 A.1 冒烟：IDENTITY/JSONB/UPSERT/部分唯一索引/表达式索引/RANGE 分区全过）。
后续方言差异（无 PostgreSQL 版时）一律在本文件以 hooks 形式登记，见 06 附录 A.1。
"""
from __future__ import annotations

from sqlalchemy.dialects import registry
from sqlalchemy.dialects.postgresql import psycopg2 as _pg_psycopg2
from alembic.ddl import postgresql as _alembic_pg

# 金仓 V8R6 兼容的 PostgreSQL 主版本（A.1 矩阵实测：PG13 特性全过）
_COMPAT_PG_VERSION = (13, 3, 0)


class KingbasePsycopg2Dialect(_pg_psycopg2.PGDialect_psycopg2):
    name = "kingbase"
    supports_statement_cache = True

    def _get_server_version_info(self, connection):  # noqa: ANN001, ANN202
        """金仓版本串不可解析，按 A.1 实测固定返回兼容 PG 版本。"""
        return _COMPAT_PG_VERSION


class KingbaseAlembicImpl(_alembic_pg.PostgresqlImpl):
    """Alembic DDL impl：金仓按 PG 内核处理（迁移走 op.create_table 等 PG 操作）。"""

    __dialect__ = "kingbase"


registry.register("kingbase", "backend.shared.persistence.dialects.kingbase.dialect", "KingbasePsycopg2Dialect")
registry.register("kingbase.psycopg2", "backend.shared.persistence.dialects.kingbase.dialect", "KingbasePsycopg2Dialect")
