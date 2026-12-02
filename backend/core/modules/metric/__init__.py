"""business/metric：指标（metric_definition/sample/aggregate；方案 §9）——03 §3.21。

M1-MT-01/02 已落地：Service（ingest/query/aggregate_1h）、ORM 模型、
分区辅助 partitioning；样本/聚合存储经 infrastructure 层 MetricStore 接口访问。

惰性导出：metricstore（infrastructure）依赖本包 partitioning，本包 service
又依赖 metricstore——延迟导入避免环。
"""

from typing import Any

__all__ = ["MetricAggregate", "MetricDefinition", "MetricSample", "MetricService"]


def __getattr__(name: str) -> Any:
    if name in ("MetricDefinition", "MetricSample", "MetricAggregate"):
        from backend.core.modules.metric import models as _m

        return getattr(_m, name)
    if name == "MetricService":
        from backend.core.modules.metric.service import MetricService

        return MetricService
    raise AttributeError(name)
