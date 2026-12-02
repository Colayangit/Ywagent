"""时间工具：一律 UTC（README §4.1）。API 进出参 ISO 8601（`2026-11-30T08:00:00Z`）。"""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """当前 UTC 时间（tz-aware）。"""
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime | None = None) -> str:
    """UTC ISO 8601，秒级精度、Z 结尾。"""
    dt = dt or utcnow()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_date_str(dt: datetime | None = None) -> str:
    """UTC yyyyMMdd（biz_no 日期段用）。"""
    dt = dt or utcnow()
    return dt.astimezone(timezone.utc).strftime("%Y%m%d")
