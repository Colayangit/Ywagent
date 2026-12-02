"""RANGE 周分区辅助（M1-MT-01；06 §13.5/§13.6 分区运维约定）。

命名：{table}_wYYYYMMDD（UTC 周一 00:00 对齐）。迁移建首两个周分区；
滚动预建/DROP 由 beat partition.maintainer 调用本模块；缺区处置（写入越界
捕获 → 告警日志 → 补建 → 重放缓冲）由 RelationalMetricStore.write_batch 承接。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

RETENTION_DAYS = {"metric_sample": 30, "metric_aggregate": 180}


def week_start(dt: datetime) -> datetime:
    """UTC 周一 00:00 对齐。"""
    dt = dt.astimezone(UTC)
    return (dt - timedelta(days=dt.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0,
    )


def partition_name(table: str, start: datetime) -> str:
    return f"{table}_w{week_start(start).strftime('%Y%m%d')}"


def _bounds(ts: datetime) -> tuple[datetime, datetime]:
    lo = week_start(ts)
    return lo, lo + timedelta(weeks=1)


def _exec(conn: Any, sql: str) -> None:
    from sqlalchemy import text as sa_text

    conn.execute(sa_text(sql))


def _scalar(conn: Any, sql: str):
    from sqlalchemy import text as sa_text

    return conn.execute(sa_text(sql)).scalar()


def ensure_partition(conn: Any, table: str, ts: datetime) -> str:
    """确保覆盖 ts 的周分区存在；已存在则幂等跳过。返回分区名。"""
    lo, hi = _bounds(ts)
    name = partition_name(table, lo)
    lo_s = lo.strftime("%Y-%m-%d %H:%M:%S+00")
    hi_s = hi.strftime("%Y-%m-%d %H:%M:%S+00")
    _exec(conn,
          f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF {table} "
          f"FOR VALUES FROM ('{lo_s}') TO ('{hi_s}')")
    logger.info("partition ensured table=%s partition=%s window=[%s, %s)", table, name, lo_s, hi_s)
    return name


def ensure_partitions_for_range(conn: Any, table: str, ts_from: datetime, ts_to: datetime) -> list[str]:
    """为 [ts_from, ts_to] 覆盖到的每个周补建分区（缺区处置补建入口）。"""
    names: list[str] = []
    cur = week_start(ts_from)
    end = week_start(ts_to)
    while cur <= end:
        name = ensure_partition(conn, table, cur)
        if name not in names:
            names.append(name)
        cur += timedelta(weeks=1)
    return names


def rolling_maintain(conn: Any, table: str, *, precreate_weeks: int = 2) -> dict:
    """滚动运维：预建未来 precreate_weeks 个周分区；DROP 超过保留期的周分区。

    返回 {created: [...], dropped: [...]}。DROP 前用 to_regclass 判存，幂等。
    """
    created: list[str] = []
    dropped: list[str] = []
    now = datetime.now(UTC)
    for i in range(precreate_weeks + 1):  # 本周 + 未来 precreate_weeks
        lo = week_start(now) + timedelta(weeks=i)
        name = ensure_partition(conn, table, lo)
        created.append(name)
    retain_days = RETENTION_DAYS.get(table, 30)
    cutoff = week_start(now) - timedelta(days=((retain_days // 7) + 1) * 7)
    wk = cutoff
    while wk < week_start(now):
        name = partition_name(table, wk)
        exists = _scalar(conn, f"SELECT to_regclass('public.{name}') IS NOT NULL")
        if exists:
            _exec(conn, f"DROP TABLE IF EXISTS {name}")
            dropped.append(name)
        wk += timedelta(weeks=1)
    logger.info("partition.maintain table=%s created=%s dropped=%s", table, created, dropped)
    return {"created": created, "dropped": dropped}
