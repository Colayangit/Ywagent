"""RelationalMetricStore（方案 §9.1 MetricStore Protocol，指标样本=主库分区表）。

业务模块经本包 MetricStore 接口访问样本/聚合（01 §4 接口隔离），
由 bootstrap 组合根绑定；当前默认绑定 RelationalMetricStore。
"""

from backend.core.infrastructure.metricstore.store import STORE, MetricStore, RelationalMetricStore

__all__ = ["STORE", "MetricStore", "RelationalMetricStore"]
