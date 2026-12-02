"""规则域证据取数适配器（EvidenceSourcePort 进程内实现，AGENTS 原则 7）。

- 指标：经 MetricService.query（modules/metric/service 公开接口，归一口径）；
- 告警 episode：经 alert 域公开模型查询（alert_episode，跨模块只读）；
- 拓扑：M1 图谱引擎未落地（M3）→ 返回 None（Evaluator 登记 missing_evidence）。

任何异常都不外抛：取数失败 → 返回 None（三值逻辑置 UNKNOWN，绝不当 FALSE）。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import text

from backend.core.modules.metric.service import MetricService

logger = logging.getLogger(__name__)

# episode.severity 不存在告警模型中（四级在 standard_fields/trigger 层）——M1 简版
# 直接按 alert_type + 资产计数，severity 过滤由调用方在窗口条件里承担。
_SEVERITY_RANK = {"info": 0, "warning": 1, "high": 2, "critical": 3}


class ServiceEvidenceAdapter:
    """EvidenceSourcePort 实现（经 Service 公开接口，拆服务时换 HTTP）。"""

    metric_service = MetricService()

    def __init__(self, session: Any) -> None:
        self._session = session

    # ── 指标序列 ───────────────────────────────────────────────────────
    def get_metric_series(self, *, metric_name: str, asset_id: int,
                          start: datetime, end: datetime) -> dict | None:
        try:
            md = self.metric_service.resolve_definition(self._session, metric_name)
            return self.metric_service.query(
                self._session, metric_id=md.metric_id, asset_id=asset_id,
                start=start, end=end,
            )
        except Exception:  # noqa: BLE001 — 查询失败置 UNKNOWN，不外抛
            logger.warning("rule evidence: metric query failed metric=%s", metric_name,
                           exc_info=True)
            return None

    # ── 告警 episode（原生 SQL 只读 alert_episode：modules 横向只经 Service，
    #    alert 域 M1 无按类型查询接口，先以只读 SQL 承接，TODO M3 收敛为 Service 方法）
    def get_episode(self, *, alert_type: str, asset_id: int | None,
                    start: datetime, end: datetime,
                    severity_min: str | None = None) -> dict | None:
        try:
            sql = (
                "SELECT count(*) AS cnt, max(last_triggered_at) AS last_ts "
                "FROM public.alert_episode "
                "WHERE alert_type = :alert_type "
                "AND first_triggered_at <= :end AND last_triggered_at >= :start"
            )
            params = {"alert_type": alert_type, "start": start, "end": end}
            if asset_id is not None:
                sql += " AND asset_id = :asset_id"
                params["asset_id"] = asset_id
            row = self._session.execute(text(sql), params).one()
            return {"count": int(row.cnt or 0), "max_severity": None,
                    "last_triggered_at": row.last_ts}
        except Exception:  # noqa: BLE001
            logger.warning("rule evidence: episode query failed type=%s", alert_type,
                           exc_info=True)
            return None

    # ── 拓扑路径（M3 落地；M1 恒缺席 → missing_evidence）────────────────
    def get_topology_path(self, *, asset_id: int, relationship: str,
                          direction: str, max_depth: int) -> list[dict] | None:
        return None  # 图谱引擎 M3（02 §8）；缺席由 Evaluator 登记为 unknown 证据
