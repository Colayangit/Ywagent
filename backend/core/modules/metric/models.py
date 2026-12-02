"""指标域 ORM 模型（映射 m1_0003_metric_ds；06 §13.4~§13.6）。

metric_sample / metric_aggregate 为 RANGE 分区表：ORM 只映射父表，
分区由迁移 + partitioning.ensure_partition 管理；主键含分区键。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class MetricBase(DeclarativeBase):
    pass


class MetricDefinition(MetricBase):
    """metric_definition（06 §13.4，A 档口径归一）。"""

    __tablename__ = "metric_definition"

    metric_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(128))
    unit: Mapped[str] = mapped_column(String(16), default="count")
    sample_period_s: Mapped[int] = mapped_column(Integer, default=60)
    source_type: Mapped[str] = mapped_column(String(16))          # PROBE/CONNECTOR/ADAPTER
    asset_mapping_json: Mapped[dict | None] = mapped_column(JSON)
    query_template: Mapped[str | None] = mapped_column(Text)
    aggregation: Mapped[str] = mapped_column(String(16), default="AVG")  # AVG/MAX/MIN/SUM
    missing_policy: Mapped[str] = mapped_column(String(16), default="UNKNOWN")  # LAST/UNKNOWN/ZERO
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class MetricSample(MetricBase):
    """metric_sample（06 §13.5，B 档追加写；父表映射，幂等键 UX 四列）。"""

    __tablename__ = "metric_sample"

    sample_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    metric_id: Mapped[int] = mapped_column(BigInteger)
    asset_id: Mapped[int] = mapped_column(BigInteger)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    value_num: Mapped[float] = mapped_column(Numeric(20, 6))
    source_batch: Mapped[str] = mapped_column(String(64))
    quality: Mapped[str] = mapped_column(String(16), default="OK")
    ingested_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")


class MetricAggregate(MetricBase):
    """metric_aggregate（06 §13.6，B 档；UX(asset_id, metric_id, period, bucket)）。"""

    __tablename__ = "metric_aggregate"

    aggregate_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    metric_id: Mapped[int] = mapped_column(BigInteger)
    asset_id: Mapped[int] = mapped_column(BigInteger)
    period: Mapped[str] = mapped_column(String(8), default="1H")
    bucket: Mapped[datetime] = mapped_column(primary_key=True)
    agg_value: Mapped[float] = mapped_column(Numeric(20, 6))
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
