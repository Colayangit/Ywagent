"""RelationalMetricStore（方案 §9.1 MetricStore Protocol；指标样本=主库分区表）。

接口隔离（01 §4）：业务模块只经本接口访问样本/聚合，不直写分区表。
方案签名为 async；M1 单体为同步 SQLAlchemy（02 §9 同口径），签名命名保持
write_batch/query/aggregate/purge 不变，拆服务时换 HTTP。

- write_batch：方言 UPSERT（UX(asset_id, metric_id, ts, source_batch)）幂等；
  越界（无匹配分区）→ 告警日志 → ensure_partitions_for_range 补建 → 重放缓冲。
- query：asset + 时间窗 + max_points 上限（MET-1005）。
- aggregate：样本 → 1H 聚合桶（definition.aggregation），UX 覆盖同桶（P1-21）。
- purge：按保留策略 DROP 到期分区（retention_days / till）。
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import text

from backend.core.modules.metric.partitioning import ensure_partitions_for_range, rolling_maintain
from backend.shared.common.errors import ApiError, error_spec
from backend.shared.common.timeutil import utcnow

logger = logging.getLogger(__name__)

MAX_POINTS = 5000
MAX_WINDOW_DAYS = 30
SAMPLE_IDEM_COLS = ("asset_id", "metric_id", "ts", "source_batch")
AGG_IDEM_COLS = ("asset_id", "metric_id", "period", "bucket")


class MetricStore(Protocol):
    """方案 §9.1 MetricStore Protocol（M1 同步门面，签名不变）。"""

    def write_batch(self, session: Any, samples: list[dict]) -> int: ...

    def query(self, session: Any, query: dict) -> dict: ...

    def aggregate(self, session: Any, query: dict) -> dict: ...

    def purge(self, session: Any, policy: dict) -> dict: ...


class RelationalMetricStore:
    """主库分区表实现（metric_sample / metric_aggregate）。"""

    # ── write_batch ────────────────────────────────────────────────────────
    def write_batch(self, session: Any, samples: list[dict]) -> int:
        """批量幂等写入样本；返回影响行数（含冲突覆盖）。

        samples 元素：{metric_id, asset_id, ts, value, source_batch, quality?}。
        批量写入不逐条提交（方案 §9.1）：单条 pg INSERT ... ON CONFLICT 多 VALUES。
        """

        from backend.core.modules.metric.models import MetricSample

        if not samples:
            return 0
        rows = []
        for s in samples:
            for col in ("metric_id", "asset_id", "ts", "value", "source_batch"):
                if s.get(col) is None:
                    raise ApiError("MT-1002", details={"missing": col})
            rows.append({
                "metric_id": int(s["metric_id"]),
                "asset_id": int(s["asset_id"]),
                "ts": s["ts"],
                "value_num": s["value"],
                "source_batch": str(s["source_batch"]),
                "quality": s.get("quality", "OK"),
            })
        table = MetricSample.__table__
        nested = session.begin_nested()  # SAVEPOINT：缺区处置不污染外层事务
        try:
            count = self._insert_samples(session, table, rows)
            nested.commit()
            return count
        except Exception as exc:  # noqa: BLE001 — 缺区处置：越界捕获
            nested.rollback()
            logger.warning(
                "metric_sample 写入越界或失败，进入缺区处置（补建分区后重放）: %s", exc,
            )
            conn = session.connection()
            ensure_partitions_for_range(conn, "metric_sample", min(r["ts"] for r in rows),
                                        max(r["ts"] for r in rows))
            return self._insert_samples(session, table, rows)  # 重放缓冲

    @staticmethod
    def _insert_samples(session: Any, table: Any, rows: list[dict]) -> int:
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(table).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=list(SAMPLE_IDEM_COLS),
            set_={
                "value_num": stmt.excluded["value_num"],
                "quality": stmt.excluded["quality"],
                "ingested_at": stmt.excluded["ingested_at"],
            },
        )
        result = session.execute(stmt)
        session.flush()
        return int(result.rowcount or 0)

    # ── query ──────────────────────────────────────────────────────────────
    def query(self, session: Any, query: dict) -> dict:
        """按资产 + 时间窗 + 归一口径查询样本；缺失点由调用方 Service 按
        metric_definition.missing_policy 补齐（归一逻辑在 Service，存储只返回实点）。"""
        from sqlalchemy import Numeric as SaNumeric
        from sqlalchemy import cast, select

        from backend.core.modules.metric.models import MetricSample

        metric_id = int(query["metric_id"])
        asset_id = int(query["asset_id"])
        start, end = query["start"], query["end"]
        max_points = min(int(query.get("max_points", MAX_POINTS)), MAX_POINTS)
        if start >= end:
            raise ApiError("MET-1005", details={"reason": "empty_window"})
        if end - start > timedelta(days=MAX_WINDOW_DAYS):
            spec = error_spec("MET-1005")
            raise ApiError("MET-1005", details={
                "reason": "window_exceeded", "max_window_days": MAX_WINDOW_DAYS,
                "message": spec.message,
            })
        stmt = (
            select(
                MetricSample.ts,
                cast(MetricSample.value_num, SaNumeric(20, 6)).label("value"),
                MetricSample.quality,
            )
            .where(
                MetricSample.metric_id == metric_id,
                MetricSample.asset_id == asset_id,
                MetricSample.ts >= start,
                MetricSample.ts < end,
            )
            .order_by(MetricSample.ts)
            .limit(max_points)
        )
        rows = session.execute(stmt).all()
        return {
            "metric_id": metric_id, "asset_id": asset_id,
            "start": start, "end": end, "max_points": max_points,
            "points": [{"ts": r[0], "value": float(r[1]), "quality": r[2]} for r in rows],
            "truncated": len(rows) >= max_points,
        }

    # ── aggregate ──────────────────────────────────────────────────────────
    def aggregate(self, session: Any, query: dict) -> dict:
        """样本 → 1H 聚合桶写入 metric_aggregate（UX 覆盖同桶，P1-21）。

        query: {metric_id, asset_id, start, end, func}；func ∈ AVG/MAX/MIN/SUM。
        """
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from backend.core.modules.metric.models import MetricAggregate

        metric_id = int(query["metric_id"])
        asset_id = int(query["asset_id"])
        start, end = query["start"], query["end"]
        func = str(query.get("func", "AVG")).upper()
        if func not in ("AVG", "MAX", "MIN", "SUM"):
            raise ApiError("MT-1002", details={"reason": "bad_func", "func": func})
        fn = {"AVG": "avg", "MAX": "max", "MIN": "min", "SUM": "sum"}[func]
        rows = session.execute(text(
            "SELECT date_trunc('hour', ts) AS bucket, "
            f"       {fn}(value_num) AS agg_value, count(*) AS sample_count "
            "FROM public.metric_sample "
            "WHERE metric_id = :m AND asset_id = :a AND ts >= :s AND ts < :e "
            "GROUP BY 1 ORDER BY 1"
        ), {"m": metric_id, "a": asset_id, "s": start, "e": end}).mappings().all()
        count = 0
        for r in rows:
            values = {
                "metric_id": metric_id, "asset_id": asset_id, "period": "1H",
                "bucket": r["bucket"], "agg_value": r["agg_value"],
                "sample_count": int(r["sample_count"]), "computed_at": utcnow(),
            }
            stmt = pg_insert(MetricAggregate.__table__).values(**values)
            stmt = stmt.on_conflict_do_update(
                index_elements=list(AGG_IDEM_COLS),
                set_={
                    "agg_value": stmt.excluded["agg_value"],
                    "sample_count": stmt.excluded["sample_count"],
                    "computed_at": stmt.excluded["computed_at"],
                },
            )
            session.execute(stmt)
            count += 1
        session.flush()
        return {"metric_id": metric_id, "asset_id": asset_id, "period": "1H", "buckets": count}

    # ── purge ──────────────────────────────────────────────────────────────
    def purge(self, session: Any, policy: dict) -> dict:
        """按保留策略 DROP 到期分区。policy: {table, till?, retention_days?}。"""
        from sqlalchemy import text as sa_text

        conn = session.connection()
        table = policy["table"]
        if table not in ("metric_sample", "metric_aggregate"):
            raise ApiError("MT-1002", details={"reason": "bad_table", "table": table})
        report = rolling_maintain(conn, table)
        if policy.get("till"):
            from backend.core.modules.metric.partitioning import partition_name

            till = policy["till"]
            name = partition_name(table, till)
            exists = conn.execute(
                sa_text(f"SELECT to_regclass('public.{name}') IS NOT NULL")
            ).scalar()
            if exists:
                from sqlalchemy import text as sa_text

                conn.execute(sa_text(f"DROP TABLE IF EXISTS {name}"))
                report["dropped"].append(name)
        return report


STORE: MetricStore = RelationalMetricStore()
