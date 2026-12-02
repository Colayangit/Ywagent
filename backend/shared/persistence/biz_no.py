"""biz_no 行级序列（M0-DB-05）：表 biz_no_seq(prefix PK, seq)。

`next_biz_no(session, prefix)` 在事务内 `INSERT ... ON CONFLICT (prefix)
DO UPDATE SET seq = biz_no_seq.seq + 1 RETURNING seq` 取当日序号
（日期取 UTC now），拼成 `{PREFIX}-{yyyyMMdd}-{序号:06d}`。
行级锁由 ON CONFLICT DO UPDATE 的行更新互斥保证并发不重号。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Table

_BIZ_NO_SEQ_DDL = (
    "CREATE TABLE IF NOT EXISTS biz_no_seq ("
    "prefix VARCHAR(8) PRIMARY KEY, seq BIGINT NOT NULL DEFAULT 0)"
)


def biz_no_seq_table(metadata: Any) -> Table:
    """biz_no_seq 表定义（迁移侧已有同名表；测试/工具侧按需复用）。"""
    from sqlalchemy import BigInteger, Column, MetaData, String

    return Table(
        "biz_no_seq",
        MetaData() if metadata is None else metadata,
        Column("prefix", String(8), primary_key=True),
        Column("seq", BigInteger, nullable=False, server_default="0"),
    )


def next_biz_no(session: Any, prefix: str, date_str: str | None = None) -> str:
    """事务内分配业务编号（前缀-日期-序号）；并发安全（行级序列）。"""
    from sqlalchemy import text

    from backend.shared.common.timeutil import utc_date_str

    if not 1 <= len(prefix) <= 8:
        raise ValueError(f"biz_no 前缀长度非法: {prefix!r}")
    day = date_str or utc_date_str()
    row = session.execute(
        text(
            "INSERT INTO biz_no_seq (prefix, seq) VALUES (:p, 1) "
            "ON CONFLICT (prefix) DO UPDATE SET seq = biz_no_seq.seq + 1 "
            "RETURNING seq"
        ),
        {"p": prefix},
    )
    seq = row.scalar_one()
    return f"{prefix}-{day}-{seq:06d}"
