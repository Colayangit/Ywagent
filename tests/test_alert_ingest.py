"""M1-AL-01/02/03 告警接收与归并集成测试（连真金仓；前缀 TESTAL，用例后清理）。

覆盖：接收计数（accepted/duplicate/rejected）、重发 10 次只落一次（接收去重 +
归并只处理一次）、超批量 429 留痕、超速率 429 留痕、原始记录不可变、
episode UPSERT 计数递增、fingerprint 稳定性、迁移表结构存在。
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.core.api.ingest.alerts import router as ingest_router
from backend.core.modules.alert.models import AlertSource, AlertSourceContract
from backend.core.modules.alert.service import AlertService, compute_fingerprint
from backend.core.workers.tasks.episode import episode_merge
from backend.shared.common.errors import ApiError

pytestmark = pytest.mark.usefixtures("kingbase_engine")


def _code() -> str:
    return f"TESTAL{uuid.uuid4().hex[:10]}"


@pytest.fixture
def db(sessionmaker_):
    s = sessionmaker_()
    yield s
    try:
        s.rollback()
    except Exception:  # noqa: BLE001
        pass
    s.close()


@pytest.fixture
def source(db) -> AlertSource:
    src = AlertSource(
        public_id="TESTAL" + uuid.uuid4().hex[:18],
        code=_code(),
        name="TESTAL 来源",
        source_type="WEBHOOK",
        auth_type="CREDENTIAL",
        source_token=f"TESTAL-tok-{uuid.uuid4().hex[:12]}",
        status="ACTIVE",
        rate_limit_per_min=1000,
        created_by="pytest-m1al",
    )
    db.add(src)
    db.flush()
    db.add(AlertSourceContract(
        source_id=src.source_id,
        supports_retry=True, supports_backfill=False,
        delivery_id_field="delivery_key", retry_window_s=300,
        max_batch_size=500, reconciliation_mode="DELIVERY_LOG",
        recovery_confirm_window_s=300, no_recovery_timeout_s=86400,
        created_by="pytest-m1al",
    ))
    db.commit()
    return src


@pytest.fixture
def client(source):
    app = FastAPI()
    app.include_router(ingest_router)

    @app.exception_handler(ApiError)
    async def _handler(request, exc):  # noqa: ANN001, ANN202
        return JSONResponse(status_code=exc.status_code, content=exc.envelope())

    return TestClient(app, raise_server_exceptions=True)


def _hdr(src: AlertSource) -> dict:
    return {"Authorization": f"Bearer {src.source_token}",
            "X-Request-Id": "TESTAL-req-" + uuid.uuid4().hex[:8]}


def _item(key: str, **extra) -> dict:
    return {
        "delivery_key": key, "alert_type": "db_connections_high",
        "occurred_at": "2026-12-01T08:00:00+00:00", "source_timezone": "Asia/Shanghai",
        "environment": "prod", "asset_ref": {"instance": "db-01"},
        "is_recovery": False, "labels": {"severity": "warning"}, **extra,
    }


def _counts(db, src: AlertSource) -> dict:
    sid = src.source_id
    return {
        "delivery": db.execute(
            text("SELECT count(*) FROM alert_delivery WHERE source_id=:s"), {"s": sid}
        ).scalar(),
        "processing": db.execute(
            text("SELECT count(*) FROM delivery_processing dp JOIN alert_delivery ad "
                 "ON ad.delivery_id=dp.delivery_id WHERE ad.source_id=:s"), {"s": sid}
        ).scalar(),
        "episodes": db.execute(
            text("SELECT count(*) FROM alert_episode WHERE source_id=:s"), {"s": sid}
        ).scalar(),
    }


# ---------------------------------------------------------------------------
# 接收成功：计数正确 + 原始记录/待办同事务
# ---------------------------------------------------------------------------

def test_receive_counts(db, client, source):
    r = client.post("/ingest/alerts", headers=_hdr(source), json={"items": [
        _item("k-1"), _item("k-2"), _item("k-1"),  # 第三条同键 → duplicate
        {"alert_type": "bad_item"},                # 缺 delivery_key → rejected
    ]})
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["accepted"] == 2 and body["duplicate"] == 1 and body["rejected"] == 1
    assert body["request_id"].startswith("TESTAL-req-")
    assert body["results"][2]["result"] == "DUPLICATED"
    assert body["results"][3]["result"] == "REJECTED"

    c = _counts(db, source)
    assert c["delivery"] == 2 and c["processing"] == 2  # 同事务各写两条

    logs = db.execute(
        text("SELECT result, count(*) FROM alert_receive_log WHERE source_id=:s "
             "GROUP BY result"), {"s": source.source_id}
    ).fetchall()
    d = dict(logs)
    assert d["ACCEPTED"] == 2 and d["DUPLICATE"] == 1 and d["REJECTED"] == 1


def test_auth_failed_401(db, client):
    r = client.post("/ingest/alerts", headers={"Authorization": "Bearer TESTAL-nope"},
                    json={"items": [_item("x")]})
    assert r.status_code == 401 and r.json()["code"] == "ALERT-1001"


# ---------------------------------------------------------------------------
# 重发 10 次只处理一次（接收去重 + q.episode 只消费一次）
# ---------------------------------------------------------------------------

def test_resend_10_processed_once(db, client, source):
    key = "TESTAL-dup-" + uuid.uuid4().hex[:8]
    accepted = 0
    for _ in range(10):
        r = client.post("/ingest/alerts", headers=_hdr(source),
                        json={"items": [_item(key)]})
        assert r.status_code == 200
        data = r.json()["data"]
        accepted += data["accepted"]
    assert accepted == 1

    c = _counts(db, source)
    assert c["delivery"] == 1 and c["processing"] == 1

    n = episode_merge()
    _ = n
    rows = db.execute(
        text("SELECT processing_state, episode_id, attempts FROM delivery_processing "
             "WHERE delivery_id=(SELECT delivery_id FROM alert_delivery "
             "WHERE source_id=:s AND delivery_key=:k)"),
        {"s": source.source_id, "k": key},
    ).fetchall()
    assert len(rows) == 1 and rows[0][0] == "DONE"
    assert rows[0][2] == 1  # 只被领取一次

    ep = db.execute(
        text("SELECT trigger_count, status, open_key FROM alert_episode "
             "WHERE episode_id=:e"), {"e": rows[0][1]}
    ).fetchone()
    assert ep[0] == 1 and ep[1] == "OPEN" and ep[2] is not None

    # 重复调用归并：无 PENDING 可领，episode 计数不再变化
    episode_merge()
    ep2 = db.execute(
        text("SELECT trigger_count FROM alert_episode WHERE episode_id=:e"),
        {"e": rows[0][1]},
    ).scalar()
    assert ep2 == 1


# ---------------------------------------------------------------------------
# 背压：超批量 / 超速率 → 429 ALERT-1029 + alert_receive_log 留痕
# ---------------------------------------------------------------------------

def test_batch_size_429_logged(db, client, source, sessionmaker_):
    db.execute(text(
        "UPDATE alert_source_contract SET max_batch_size=2 WHERE source_id=:s"
    ), {"s": source.source_id})
    db.execute(text(
        "UPDATE alert_source SET bp_batch_max=2 WHERE source_id=:s"), {"s": source.source_id}
    )
    db.commit()

    r = client.post("/ingest/alerts", headers=_hdr(source),
                    json={"items": [_item("b-1"), _item("b-2"), _item("b-3")]})
    assert r.status_code == 429 and r.json()["code"] == "ALERT-1029"
    # 留痕在独立事务提交，主事务回滚不影响
    cnt = db.execute(
        text("SELECT count(*) FROM alert_receive_log WHERE source_id=:s "
             "AND result='RATE_LIMITED'"), {"s": source.source_id}
    ).scalar()
    assert cnt == 1
    assert _counts(db, source)["delivery"] == 0


def test_rate_limit_429_logged(db, client, source):
    db.execute(text(
        "UPDATE alert_source SET rate_limit_per_min=1 WHERE source_id=:s"
    ), {"s": source.source_id})
    db.commit()

    r1 = client.post("/ingest/alerts", headers=_hdr(source),
                     json={"items": [_item("r-1")]})
    assert r1.status_code == 200
    r2 = client.post("/ingest/alerts", headers=_hdr(source),
                     json={"items": [_item("r-2")]})
    assert r2.status_code == 429 and r2.json()["code"] == "ALERT-1029"
    cnt = db.execute(
        text("SELECT count(*) FROM alert_receive_log WHERE source_id=:s "
             "AND result='RATE_LIMITED'"), {"s": source.source_id}
    ).scalar()
    assert cnt == 1


# ---------------------------------------------------------------------------
# 原始记录不可变：重复投递不改写原始报文
# ---------------------------------------------------------------------------

def test_raw_payload_immutable(db, client, source):
    key = "TESTAL-imm-" + uuid.uuid4().hex[:8]
    client.post("/ingest/alerts", headers=_hdr(source),
                json={"items": [_item(key, labels={"severity": "critical"})]})
    r = client.post("/ingest/alerts", headers=_hdr(source),
                    json={"items": [_item(key, labels={"severity": "changed"})]})
    assert r.status_code == 200 and r.json()["data"]["duplicate"] == 1

    raw = db.execute(
        text("SELECT raw_payload_json FROM alert_delivery "
             "WHERE source_id=:s AND delivery_key=:k"),
        {"s": source.source_id, "k": key},
    ).scalar()
    assert raw["labels"]["severity"] == "critical"
    assert _counts(db, source)["delivery"] == 1


# ---------------------------------------------------------------------------
# episode UPSERT：同指纹后续触发计数递增；不同指纹开新发作
# ---------------------------------------------------------------------------

def test_episode_upsert_counts(db, client, source):
    env_asset = {"environment": "prod", "asset_ref": {"instance": "db-01"}}
    client.post("/ingest/alerts", headers=_hdr(source),
                json={"items": [_item("e-1", **env_asset)]})
    client.post("/ingest/alerts", headers=_hdr(source),
                json={"items": [_item("e-2", **env_asset)]})   # 同指纹
    client.post("/ingest/alerts", headers=_hdr(source),
                json={"items": [_item("e-3", environment="uat",
                                      asset_ref={"instance": "db-01"})]})  # 不同指纹
    episode_merge()

    eps = db.execute(
        text("SELECT fingerprint, trigger_count, status FROM alert_episode "
             "WHERE source_id=:s ORDER BY episode_id"), {"s": source.source_id}
    ).fetchall()
    assert len(eps) == 2
    counts = sorted(e[1] for e in eps)
    assert counts == [1, 2]
    assert all(e[2] == "OPEN" for e in eps)
    # 每条 delivery 待办 DONE 且回链 episode_id
    bad = db.execute(
        text("SELECT count(*) FROM delivery_processing WHERE processing_state<>'DONE' "
             "AND delivery_id IN (SELECT delivery_id FROM alert_delivery "
             "WHERE source_id=:s)"), {"s": source.source_id}
    ).scalar()
    assert bad == 0


def test_recovery_message_done_without_episode_change(db, client, source):
    client.post("/ingest/alerts", headers=_hdr(source),
                json={"items": [_item("rc-1", is_recovery=True)]})
    episode_merge()
    assert db.execute(
        text("SELECT count(*) FROM alert_episode WHERE source_id=:s"), {"s": source.source_id}
    ).scalar() == 0
    state = db.execute(
        text("SELECT processing_state FROM delivery_processing dp "
             "JOIN alert_delivery ad ON ad.delivery_id=dp.delivery_id "
             "WHERE ad.source_id=:s"), {"s": source.source_id}
    ).scalar()
    assert state == "DONE"


# ---------------------------------------------------------------------------
# fingerprint 稳定性：同输入同指纹（键序无关），异输入异指纹
# ---------------------------------------------------------------------------

def test_fingerprint_stability():
    a = compute_fingerprint(7, "prod", '{"instance":"db-01"}', "cpu_high",
                            {"b": 2, "a": 1})
    b = compute_fingerprint(7, "prod", '{"instance":"db-01"}', "cpu_high",
                            {"a": 1, "b": 2})
    assert a == b and len(a) == 64
    assert a != compute_fingerprint(7, "uat", '{"instance":"db-01"}', "cpu_high",
                                    {"a": 1, "b": 2})
    assert a != compute_fingerprint(8, "prod", '{"instance":"db-01"}', "cpu_high",
                                    {"a": 1, "b": 2})
    # 空参归一化不炸
    assert len(compute_fingerprint(1, None, None, "t")) == 64


# ---------------------------------------------------------------------------
# 迁移表结构与关键唯一约束（m1_0001_alert）
# ---------------------------------------------------------------------------

def test_migration_tables_and_constraints(kingbase_engine):
    from sqlalchemy import inspect

    insp = inspect(kingbase_engine)
    for t in ("alert_source", "alert_source_contract", "alert_delivery",
              "alert_receive_log", "alert_episode", "delivery_processing"):
        assert t in insp.get_table_names(), f"缺少告警域表 {t}"

    ux_delivery = {tuple(i["column_names"]) for i in insp.get_indexes("alert_delivery")}
    assert ("source_id", "delivery_key") in ux_delivery

    ep_ux = {i["name"] for i in insp.get_indexes("alert_episode")}
    assert "ux_alert_episode_open_key" in ep_ux  # 可空激活键普通唯一索引（06 §1.1 R1）

    proc_pk = [c["name"] for c in insp.get_columns("delivery_processing")]
    assert proc_pk[0] == "delivery_id"  # delivery 唯一=主键
