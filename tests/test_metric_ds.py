"""M1-MT/DS 集成测试（连真金仓；前缀 TESTMT/TESTDS，用例后清理）。

覆盖（任务卡验收）：
- write_batch 幂等重放（同批重放不产生重复行、值覆盖）；
- query 缺失策略三分支（LAST 前值 / UNKNOWN None / ZERO 0）；
- 分区越界补建（写未来周 → 缺区处置捕获 → 补建 → 重放成功）；
- 聚合正确（1H 桶 AVG，重跑幂等）；
- datasource CRUD + test_connection（拒绝统一文案）+ preview 脱敏
  + EgressGuard 内网地址拒绝（127.0.0.1）；
- 降频复位（连续失败 ≥3 → 周期×2 上限 300s；成功复位）；
- 迁移结构（m1_0003_metric_ds：分区表 / 幂等键）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from backend.core.modules.datasource.models import Datasource
from backend.core.modules.datasource.service import DataSourceService
from backend.core.modules.metric.models import MetricDefinition
from backend.core.modules.metric.service import MetricService
from backend.core.workers.tasks.metric import metric_collect
from backend.core.workers.tasks.partition import partition_maintainer
from backend.shared.common.errors import ApiError
from backend.shared.persistence.base import transactional

pytestmark = pytest.mark.usefixtures("kingbase_engine")


def _name() -> str:
    return f"TESTMT.{uuid.uuid4().hex[:10]}"


def _run_tx(fn):
    @transactional()
    def _run():
        from backend.shared.persistence.base import current_session

        return fn(current_session())

    return _run()


def _def(session=None, *, policy: str = "UNKNOWN", period_s: int = 60) -> MetricDefinition:
    md = MetricDefinition(
        name=_name(), unit="percent", sample_period_s=period_s,
        source_type="CONNECTOR", aggregation="AVG", missing_policy=policy,
        created_by="pytest-m1mt",
    )
    if session is not None:
        session.add(md)
        session.flush()
    return md


def _samples(metric_id: int, asset_id: int, base: datetime, count: int, batch: str,
             *, step_s: int = 60) -> list[dict]:
    return [
        {
            "metric_id": metric_id, "asset_id": asset_id,
            "ts": base + timedelta(seconds=step_s * i),
            "value": float(i + 1), "source_batch": batch,
        }
        for i in range(count)
    ]


# ---------------------------------------------------------------- MT-02 基础

def test_write_batch_idempotent_replay(sessionmaker_) -> None:
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with sessionmaker_() as s:
        md = _def(s)
        s.commit()
        svc = MetricService()

        @transactional()
        def _write() -> int:
            from backend.shared.persistence.base import current_session

            return svc.ingest_samples(current_session(), _samples(
                md.metric_id, 9001, base, 5, f"TESTMT-b-{uuid.uuid4().hex[:8]}",
            ))

        n1 = _write()
        assert n1 == 5
        # 幂等重放：同批（同 source_batch + 同 ts）→ 覆盖，不新增
        batch2 = _samples(md.metric_id, 9001, base, 5, "TESTMT-replay-fixed")

        @transactional()
        def _write2() -> None:
            from backend.shared.persistence.base import current_session

            svc.ingest_samples(current_session(), batch2)

        _write2()
        _write2()  # 再放一次，仍 5 行
        s2 = sessionmaker_()
        cnt = s2.execute(text(
            "SELECT count(*) FROM metric_sample WHERE metric_id=:m AND asset_id=:a "
            "AND source_batch='TESTMT-replay-fixed'"
        ), {"m": md.metric_id, "a": 9001}).scalar()
        assert cnt == 5
        s2.close()


def test_query_missing_policy_three_branches(sessionmaker_) -> None:
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    sm = sessionmaker_
    with sm() as s:
        defs = {p: _def(s, policy=p, period_s=60) for p in ("LAST", "UNKNOWN", "ZERO")}
        s.commit()
        for md in defs.values():
            # 只写 t+0 与 t+2min 两个实点，t+1min 缺失
            MetricService().ingest_samples(s, [
                {"metric_id": md.metric_id, "asset_id": 9002, "ts": base,
                 "value": 7.0, "source_batch": f"TESTMT-q-{uuid.uuid4().hex[:6]}"},
                {"metric_id": md.metric_id, "asset_id": 9002,
                 "ts": base + timedelta(minutes=2), "value": 9.0,
                 "source_batch": f"TESTMT-q-{uuid.uuid4().hex[:6]}"},
            ])
        s.commit()
        svc = MetricService()
        rows = {}
        for p, md in defs.items():
            res = svc.query(s, metric_id=md.metric_id, asset_id=9002,
                            start=base, end=base + timedelta(minutes=4))
            rows[p] = res
        # LAST：缺失点取前值 7.0
        assert rows["LAST"]["points"][1]["value"] == 7.0
        assert rows["LAST"]["points"][1]["quality"] == "ESTIMATED"
        assert rows["LAST"]["points"][0]["value"] == 7.0
        # UNKNOWN：缺失点 None
        assert rows["UNKNOWN"]["points"][1]["value"] is None
        # ZERO：缺失点 0
        assert rows["ZERO"]["points"][1]["value"] == 0.0
        # 三者实点数一致
        assert rows["LAST"]["raw_count"] == rows["UNKNOWN"]["raw_count"] == 2

        # 越限：窗口/点数
        with pytest.raises(ApiError) as ei:
            svc.query(s, metric_id=defs["LAST"].metric_id, asset_id=9002,
                      start=base - timedelta(days=31), end=base)
        assert ei.value.code == "MET-1005"

        # 指标不存在
        with pytest.raises(ApiError) as ei2:
            svc.query(s, metric_id=99999999, asset_id=1,
                      start=base, end=base + timedelta(minutes=1))
        assert ei2.value.code == "MT-1001"


def test_partition_out_of_range_backfill(sessionmaker_) -> None:
    """写未来两周外样本 → 越界捕获 → 补建 → 重放成功（缺区处置）。"""
    far = datetime.now(UTC) + timedelta(days=60)
    with sessionmaker_() as s:
        md = _def(s)
        s.commit()
        batch = f"TESTMT-p-{uuid.uuid4().hex[:6]}"
        n = MetricService().ingest_samples(s, [
            {"metric_id": md.metric_id, "asset_id": 9003, "ts": far,
             "value": 1.5, "source_batch": batch},
        ])
        s.commit()
        assert n == 1
        cnt = s.execute(text(
            "SELECT count(*) FROM metric_sample WHERE metric_id=:m AND ts=:ts"
        ), {"m": md.metric_id, "ts": far}).scalar()
        assert cnt == 1


def test_aggregate_1h_correct_and_idempotent(sessionmaker_) -> None:
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with sessionmaker_() as s:
        md = _def(s, policy="UNKNOWN")  # aggregation=AVG
        s.commit()
        svc = MetricService()
        batch = f"TESTMT-a-{uuid.uuid4().hex[:6]}"
        svc.ingest_samples(s, _samples(md.metric_id, 9004, base, 6, batch, step_s=600))
        s.commit()
        r1 = svc.aggregate_1h(s, metric_id=md.metric_id, asset_id=9004,
                              start=base, end=base + timedelta(hours=1))
        s.commit()
        assert r1["buckets"] == 1
        row = s.execute(text(
            "SELECT agg_value, sample_count, period FROM metric_aggregate "
            "WHERE metric_id=:m AND asset_id=:a AND period='1H'"
        ), {"m": md.metric_id, "a": 9004}).fetchone()
        # 1..6 平均 3.5
        assert float(row[0]) == pytest.approx(3.5)
        assert int(row[1]) == 6
        # 重跑幂等：同桶覆盖不新增
        svc.aggregate_1h(s, metric_id=md.metric_id, asset_id=9004,
                         start=base, end=base + timedelta(hours=1))
        s.commit()
        cnt = s.execute(text(
            "SELECT count(*) FROM metric_aggregate WHERE metric_id=:m AND asset_id=:a"
        ), {"m": md.metric_id, "a": 9004}).scalar()
        assert cnt == 1


def test_partition_maintainer_rolling(sessionmaker_) -> None:
    report = partition_maintainer()
    for t in ("metric_sample", "metric_aggregate"):
        assert report[t]["created"], f"{t} 应预建周分区"
        assert any(n.startswith(t + "_w") for n in report[t]["created"])


# ---------------------------------------------------------------- MT-03 降频

def _mk_datasource(session, *, type_: str = "HTTP", params: dict | None = None) -> Datasource:
    ds = Datasource(
        public_id="TESTDS" + uuid.uuid4().hex[:20], name=f"TESTDS-{uuid.uuid4().hex[:10]}",
        type=type_, params_json=params or {}, egress_purpose="DATASOURCE",
        status="ACTIVE", created_by="pytest-m1mt",
    )
    session.add(ds)
    session.flush()
    return ds


def test_throttle_degrade_and_reset(sessionmaker_) -> None:
    with sessionmaker_() as s:
        ds = _mk_datasource(s)
        svc = MetricService()
        p1 = svc.note_collect_failure(ds, "timeout-1")
        svc.note_collect_failure(ds, "timeout-2")
        assert p1 == MetricService.BASE_PERIOD_S  # 未达阈值不降频
        p3 = svc.note_collect_failure(ds, "timeout-3")
        assert p3 == MetricService.BASE_PERIOD_S * 2
        p4 = svc.note_collect_failure(ds, "timeout-4")
        p5 = svc.note_collect_failure(ds, "timeout-5")
        p6 = svc.note_collect_failure(ds, "timeout-6")
        assert p6 == MetricService.THROTTLE_MAX_S  # 上限 5min
        assert p6 >= p5 >= p4 > p3
        svc.note_collect_success(ds)
        assert (ds.sync_cursor_json or {}).get("throttle") is None  # 复位
        s.rollback()


def test_metric_collect_task_http_flow(sessionmaker_, monkeypatch) -> None:
    """metric.collect：HTTP 数据源经 EgressGuard 拉取（mock 传输层），失败降频。"""
    with sessionmaker_() as s:
        md = _def(s)
        # 本地起不起服务不重要：URL 指向一个会被 EgressGuard 拒绝的内网地址，
        # 任务应捕获异常并降频登记（HTTP 通道 + 超时 + 拒绝语义的集成验证）
        ds = _mk_datasource(s, params={
            "url": "http://127.0.0.1:1/metrics.json",
            "metric_id": md.metric_id, "asset_id": 9005,
        })
        s.commit()
        result = metric_collect(ds.datasource_id)
        assert result["collected"] == 0
        s2 = sessionmaker_()
        row = s2.execute(text(
            "SELECT sync_cursor_json FROM datasource WHERE datasource_id=:d"
        ), {"d": ds.datasource_id}).mappings().one()
        th = (row["sync_cursor_json"] or {}).get("throttle") or {}
        assert th.get("consecutive_failures") == 1
        s2.close()
        s.rollback()


# ---------------------------------------------------------------- DS-01

def test_datasource_crud_lifecycle(sessionmaker_) -> None:
    with sessionmaker_() as s:
        svc = DataSourceService()
        # EgressGuard 拒绝回环：创建即拒（DS-1002 统一文案）
        with pytest.raises(ApiError) as ei:
            svc.create(s, name=f"TESTDS-{uuid.uuid4().hex[:8]}", type_="HTTP",
                       params={"url": "http://127.0.0.1:8080/api"},
                       egress_purpose="DATASOURCE", created_by="pytest-m1mt")
        assert ei.value.code == "DS-1002"
        assert ei.value.message == "目标不可达或不被允许"
        s.rollback()

        # 公网形态 URL 创建成功（不真正外呼：仅登记 + DNS 校验通过）
        ds = svc.create(s, name=f"TESTDS-{uuid.uuid4().hex[:8]}", type_="HTTP",
                        params={"url": "https://example.com/api",
                                "row_path": "items"},
                        egress_purpose="DATASOURCE", created_by="pytest-m1mt")
        s.commit()
        ds_id = ds.datasource_id

        got = svc.get(s, ds_id)
        assert got.type == "HTTP" and got.status == "ACTIVE"
        rev_before = got.revision
        # 更新 CAS
        upd = svc.update(s, ds_id, values={"status": "DISABLED"},
                         expected_revision=rev_before, updated_by="pytest-m1mt")
        assert upd.status == "DISABLED"
        # 旧 revision 冲突（用更新前的 revision 提交）
        with pytest.raises(ApiError) as ei2:
            svc.update(s, ds_id, values={"status": "ACTIVE"},
                       expected_revision=rev_before, updated_by="pytest-m1mt")
        assert ei2.value.code == "COMMON-1409"
        # 删除
        svc.delete(s, ds_id, deleted_by="pytest-m1mt")
        s.commit()
        assert s.execute(text(
            "SELECT count(*) FROM datasource WHERE datasource_id=:d"
        ), {"d": ds_id}).scalar() == 0


def test_datasource_test_connection_deny(sessionmaker_, monkeypatch) -> None:
    """test_connection：非 2xx/异常 → 统一 DS-1002 文案（mock 传输层，不出网）。"""
    import backend.core.modules.datasource.service as ds_svc_mod
    from backend.shared.security.egress import EgressDenied

    class _FailingClient:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            raise EgressDenied("address denied: 127.0.0.1")  # 传输层拒绝（详细原因）

    monkeypatch.setattr(ds_svc_mod, "_guard",
                        lambda: type("G", (), {
                            "client": staticmethod(lambda purpose, timeout_s: _FailingClient()),
                            "check_url": staticmethod(lambda url, purpose: None),
                        })())
    with sessionmaker_() as s:
        svc = DataSourceService()
        ds = svc.create(s, name=f"TESTDS-{uuid.uuid4().hex[:8]}", type_="HTTP",
                        params={"url": "https://example.com/x"},
                        created_by="pytest-m1mt")
        s.commit()
        with pytest.raises(ApiError) as ei:
            svc.test_connection(s, ds.datasource_id, actor="pytest-m1mt")
        assert ei.value.code == "DS-1002"
        assert ei.value.message == "目标不可达或不被允许"
        # last_test 登记 FAILED
        s.rollback()
        s2 = sessionmaker_()
        row = s2.execute(text(
            "SELECT last_test_result FROM datasource WHERE datasource_id=:d"
        ), {"d": ds.datasource_id}).one()
        assert row[0] == "FAILED"
        s2.close()


def test_datasource_preview_masking(sessionmaker_, monkeypatch) -> None:
    """preview：HTTP JSON 取样 ≤20 行 + 敏感字段打码（mock 传输层，不出网）。"""

    payload = {
        "items": [
            {"host": f"h{i}", "password": f"p{i}", "api_token": f"t{i}",
             "value": i, "secret_key": f"s{i}"}
            for i in range(25)
        ],
    }

    class _FakeResp:
        status_code = 200

        def json(self):
            return payload

    class _FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            assert str(url).startswith("https://example.invalid")
            return _FakeResp()

    from backend.shared.security import egress as egress_mod

    monkeypatch.setattr(egress_mod.EgressGuard, "client",
                        lambda self, purpose, timeout_s: _FakeClient())
    monkeypatch.setattr(egress_mod.EgressGuard, "check_url",
                        lambda self, url, purpose: None)

    with sessionmaker_() as s:
        svc = DataSourceService()
        ds = svc.create(s, name=f"TESTDS-{uuid.uuid4().hex[:8]}", type_="HTTP",
                        params={"url": "https://example.invalid/api", "row_path": "items"},
                        created_by="pytest-m1mt")
        s.commit()
        res = svc.preview(s, ds.datasource_id, actor="pytest-m1mt")
        assert res["row_count"] == 20  # ≤20 行
        for r in res["rows"]:
            assert r["password"] == "******"
            assert r["api_token"] == "******"
            assert r["secret_key"] == "******"
            assert r["host"] != "******"
            assert r["value"] != "******"


def test_datasource_egress_private_denied(sessionmaker_) -> None:
    """EgressGuard：内网地址（127.0.0.1 / 10.x）一律拒绝（DS-1002）。"""
    from backend.shared.security.egress import EgressDenied, EgressGuard

    guard = EgressGuard()
    for url in ("http://127.0.0.1:54321/db", "http://10.0.0.5/api",
                "http://192.168.1.10/x", "http://169.254.169.254/latest"):
        with pytest.raises(EgressDenied):
            guard.check_url(url, purpose="DATASOURCE")


# ---------------------------------------------------------------- 迁移结构

def test_metric_migration_structure(kingbase_engine) -> None:
    from sqlalchemy import inspect

    insp = inspect(kingbase_engine)
    md_cols = {c["name"] for c in insp.get_columns("metric_definition")}
    assert {"metric_id", "name", "unit", "sample_period_s", "source_type",
            "asset_mapping_json", "query_template", "aggregation", "missing_policy",
            "created_at", "created_by", "updated_at", "updated_by"} <= md_cols
    ds_cols = {c["name"] for c in insp.get_columns("datasource")}
    assert {"datasource_id", "name", "type", "params_json", "credential_ref",
            "egress_purpose", "status", "last_test_at", "sync_cursor_json"} <= ds_cols
    # 分区表：父表存在且至少有本周周分区
    with kingbase_engine.connect() as conn:
        for t in ("metric_sample", "metric_aggregate"):
            n = conn.execute(text(
                "SELECT count(*) FROM pg_class c JOIN pg_inherits i ON i.inhrelid = c.oid "
                f"WHERE i.inhparent = 'public.{t}'::regclass"
            )).scalar()
            assert n >= 2, f"{t} 应有首批 2 个周分区"
    # 幂等唯一键
    ms_ux = {tuple(i["column_names"]) for i in insp.get_indexes("metric_sample")}
    assert ("asset_id", "metric_id", "ts", "source_batch") in ms_ux
    ma_ux = {tuple(i["column_names"]) for i in insp.get_indexes("metric_aggregate")}
    assert ("asset_id", "metric_id", "period", "bucket") in ma_ux
