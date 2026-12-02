"""pytest 共享夹具：金仓实库连接、迁移基线、测试数据清理。

DSN 取 OPS_DB_DSN；不可达时相关测试 skip（本地无库不阻塞单测）。
"""

from __future__ import annotations

import os

import pytest

# 环境默认值（ENV-05：套件自足）：必须在任何 get_settings() 首次调用前设好，
# 否则 lru_cache 快照缺 MinIO/Milvus/Redis 导致后续知识域用例假失败。
os.environ.setdefault("OPS_DB_DSN",
                      "kingbase+psycopg2://ywops:local-test-kingbase@127.0.0.1:54321/yw_agent")
os.environ.setdefault("OPS_REDIS_URL", "redis://127.0.0.1:16379/0")
os.environ.setdefault("OPS_MINIO_ENDPOINT", "http://127.0.0.1:19000")
os.environ.setdefault("OPS_MINIO_ACCESS_KEY", "ywops")
os.environ.setdefault("OPS_MINIO_SECRET_KEY", "local-test-minio")
os.environ.setdefault("OPS_MILVUS_URI", "http://127.0.0.1:19530")
os.environ.setdefault("OPS_NEO4J_URI", "bolt://127.0.0.1:17687")
os.environ.setdefault("OPS_NEO4J_PASSWORD", "local-test-neo4j")

DSN = os.environ.get(
    "OPS_DB_DSN",
    "kingbase+psycopg2://ywops:local-test-kingbase@127.0.0.1:54321/yw_agent",
)

# Neo4j 实测环境默认值（get_settings 进程级缓存，须在任何用例前注入）
os.environ.setdefault("OPS_NEO4J_URI", "bolt://127.0.0.1:17687")
os.environ.setdefault("OPS_NEO4J_PASSWORD", "local-test-neo4j")


def _alembic_upgrade(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    os.environ["OPS_DB_DSN"] = DSN
    cfg = Config("alembic.ini")
    command.upgrade(cfg, revision)


@pytest.fixture(scope="session")
def kingbase_engine():
    from sqlalchemy import create_engine, text

    import backend.shared.persistence.dialects.kingbase.dialect  # noqa: F401

    try:
        engine = create_engine(DSN, pool_size=24, max_overflow=8, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"金仓实库不可达，跳过持久层集成测试: {exc}")
    _alembic_upgrade("head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def sessionmaker_(kingbase_engine):
    from sqlalchemy.orm import sessionmaker

    return sessionmaker(bind=kingbase_engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
def _default_sessionmaker_binding(sessionmaker_):
    """让 @transactional 使用测试 sessionmaker（session 级，仅金仓用例生效）。"""
    from backend.shared.persistence import base as persistence_base

    persistence_base.set_default_sessionmaker(sessionmaker_)
    yield
    persistence_base.set_default_sessionmaker(None)


@pytest.fixture(scope="session", autouse=True)
def _neo4j_stale_batch_purge(kingbase_engine):
    """会话启动清理：删除业务库已无 graph_build 行引用的 Neo4j 残留批次节点。

    背景：conftest 每例清理 biz_no_seq(BLD) → build_id 跨会话复用，历史中断
    会话遗留的同 build_id 节点会造成 count_mismatch 串扰（E2E 验收发现）。
    """
    try:
        from neo4j import GraphDatabase

        from sqlalchemy import text

        from backend.settings import get_settings

        with kingbase_engine.connect() as conn:
            live = {
                str(r[0]) for r in conn.execute(
                    text("SELECT build_id FROM public.graph_build")
                ).fetchall()
            }
        cfg = get_settings()
        driver = GraphDatabase.driver(
            cfg.neo4j_uri, auth=(cfg.neo4j_user, cfg.neo4j_password))
        try:
            driver.execute_query(
                "MATCH (n) WHERE NOT toString(n.build_id) IN $live DETACH DELETE n",
                live=sorted(live),
            )
        finally:
            driver.close()
    except Exception:  # noqa: BLE001 — Neo4j 不可达时跳过（相关用例自行 skip）
        pass
    yield


@pytest.fixture(autouse=True)
def _cleanup_test_rows(kingbase_engine):
    """用例后清理本测试写入的数据行（按测试标识前缀）；表缺失时静默跳过。"""
    yield
    from sqlalchemy import text

    stmts = [
        "DELETE FROM public.sys_user_role WHERE user_id IN (SELECT sys_user_id FROM public.sys_user WHERE username LIKE 'TESTID%' OR created_by = 'pytest-m0id')",
        "DELETE FROM public.sys_role_permission WHERE role_id IN (SELECT role_id FROM public.sys_role WHERE code LIKE 'TESTID%' OR created_by = 'pytest-m0id')",
        "DELETE FROM public.resource_grant WHERE created_by = 'pytest-m0id' OR scope_json::text LIKE '%TESTID%'",
        "DELETE FROM public.sys_session WHERE user_id IN (SELECT sys_user_id FROM public.sys_user WHERE username LIKE 'TESTID%' OR created_by = 'pytest-m0id')",
        "DELETE FROM public.credential WHERE ref_key LIKE 'TESTID%' OR created_by = 'pytest-m0id'",
        "DELETE FROM public.audit_log WHERE created_by = 'pytest-m0id' OR subject_id LIKE 'TESTID%' OR object_id LIKE 'TESTID%'",
        "DELETE FROM public.sys_user WHERE username LIKE 'TESTID%' OR created_by = 'pytest-m0id'",
        "DELETE FROM public.sys_role WHERE code LIKE 'TESTID%' OR created_by = 'pytest-m0id'",
        "DELETE FROM public.sys_org WHERE code LIKE 'TESTID%' OR created_by = 'pytest-m0id'",
        "DELETE FROM job_attempt WHERE job_id IN (SELECT job_id FROM job WHERE public_id LIKE 'TESTTK%' OR created_by = 'pytest-m0db')",
        "DELETE FROM outbox WHERE public_id LIKE 'TESTOBX%' OR operation_key LIKE 'TESTTK%' OR created_by = 'pytest-m0db'",
        "DELETE FROM message WHERE public_id LIKE 'TESTMSG%' OR created_by = 'pytest-m0db'",
        "DELETE FROM session_state WHERE public_id LIKE 'TESTSES%' OR created_by = 'pytest-m0db'",
        "DELETE FROM job WHERE public_id LIKE 'TESTJOB%' OR public_id LIKE 'TESTTK%' OR created_by = 'pytest-m0db'",
        "DELETE FROM job_attempt WHERE job_id IN (SELECT job_id FROM job WHERE idempotency_key LIKE 'retry-%')",
        "DELETE FROM job WHERE idempotency_key LIKE 'retry-%'",
        "DELETE FROM reconciliation_record WHERE reconciled_by LIKE 'TESTTKAPI%' OR created_by LIKE 'TESTTKAPI%'",
        "DELETE FROM public.sys_user WHERE username LIKE 'test_user_%' OR created_by = 'pytest-m0db'",
        "DELETE FROM biz_no_seq WHERE prefix LIKE 'T%'",
        # M0-MG 模型网关（TESTMG / pytest-m0mg）
        "DELETE FROM public.usage_log WHERE created_by = 'pytest-m0mg' OR request_id LIKE 'TESTMG%' OR config_id IN (SELECT config_id FROM public.model_config WHERE created_by = 'pytest-m0mg')",
        "DELETE FROM public.model_route WHERE created_by = 'pytest-m0mg' OR config_id IN (SELECT config_id FROM public.model_config WHERE created_by = 'pytest-m0mg')",
        "DELETE FROM public.model_config WHERE created_by = 'pytest-m0mg' OR model_name LIKE 'TESTMG%'",
        "DELETE FROM public.model_provider WHERE created_by = 'pytest-m0mg' OR name LIKE 'TESTMG%'",
        "DELETE FROM public.prompt_version WHERE created_by = 'pytest-m0mg' OR name LIKE 'TESTMG%'",
        # M1-AL 告警域（TESTAL / pytest-m1al）
        "DELETE FROM incident_alert WHERE alert_episode_id IN (SELECT episode_id FROM alert_episode WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%') OR created_by = 'pytest-m1al')",
        "DELETE FROM delivery_processing WHERE delivery_id IN (SELECT delivery_id FROM alert_delivery WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%'))",
        "DELETE FROM alert_receive_log WHERE request_id LIKE 'TESTAL%' OR created_by = 'pytest-m1al' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%')",
        "DELETE FROM alert_episode WHERE public_id LIKE 'TESTAL%' OR created_by = 'pytest-m1al' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%')",
        "DELETE FROM alert_delivery WHERE public_id LIKE 'TESTAL%' OR created_by = 'pytest-m1al' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%')",
        "DELETE FROM alert_source_contract WHERE created_by = 'pytest-m1al' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTAL%')",
        "DELETE FROM alert_source WHERE code LIKE 'TESTAL%' OR created_by = 'pytest-m1al'",
        # M1-IN 事件域（TESTIN / pytest-m1in）
        "DELETE FROM review_record WHERE incident_id IN (SELECT incident_id FROM incident WHERE public_id LIKE 'TESTIN%' OR biz_no LIKE 'TESTIN%' OR created_by = 'pytest-m1in') OR created_by = 'pytest-m1in'",
        "DELETE FROM incident_alert WHERE alert_episode_id IN (SELECT episode_id FROM alert_episode WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%') OR created_by = 'pytest-m1in' OR public_id LIKE 'TESTIN%') OR incident_id IN (SELECT incident_id FROM incident WHERE public_id LIKE 'TESTIN%' OR biz_no LIKE 'TESTIN%' OR created_by = 'pytest-m1in')",
        "DELETE FROM incident WHERE public_id LIKE 'TESTIN%' OR biz_no LIKE 'TESTIN%' OR created_by = 'pytest-m1in'",
        "DELETE FROM alert_episode WHERE public_id LIKE 'TESTIN%' OR created_by = 'pytest-m1in' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%')",
        "DELETE FROM delivery_processing WHERE delivery_id IN (SELECT delivery_id FROM alert_delivery WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%'))",
        "DELETE FROM alert_receive_log WHERE request_id LIKE 'TESTIN%' OR created_by = 'pytest-m1in' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%')",
        "DELETE FROM alert_delivery WHERE public_id LIKE 'TESTIN%' OR created_by = 'pytest-m1in' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%')",
        "DELETE FROM alert_source_contract WHERE created_by = 'pytest-m1in' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'TESTIN%')",
        "DELETE FROM alert_source WHERE code LIKE 'TESTIN%' OR created_by = 'pytest-m1in'",
        # M1-MT/DS 指标与数据源（TESTMT/TESTDS / pytest-m1mt）
        "DELETE FROM metric_sample WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTMT%' OR created_by = 'pytest-m1mt') OR created_by = 'pytest-m1mt'",
        "DELETE FROM metric_aggregate WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTMT%' OR created_by = 'pytest-m1mt') OR created_by = 'pytest-m1mt'",
        "DELETE FROM metric_definition WHERE name LIKE 'TESTMT%' OR created_by = 'pytest-m1mt'",
        "DELETE FROM datasource WHERE name LIKE 'TESTDS%' OR created_by = 'pytest-m1mt'",
        # M1-RU 规则域（TESTRU / pytest-m1ru）
        "DELETE FROM rule_rule_deps WHERE rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTRU%' OR created_by = 'pytest-m1ru') OR depends_on_rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTRU%' OR created_by = 'pytest-m1ru')",
        "DELETE FROM rule_version WHERE code LIKE 'TESTRU%' OR created_by = 'pytest-m1ru'",
        "DELETE FROM rule_set WHERE name LIKE 'TESTRU%' OR created_by = 'pytest-m1ru'",
        "DELETE FROM audit_log WHERE created_by = 'pytest-m1ru' OR event_code LIKE 'RULE_%'",
        "DELETE FROM audit_log WHERE created_by = 'pytest-m1mt' OR event_code LIKE 'DATASOURCE_%'",
        # M1-DG 诊断域（TESTDG / pytest-m1dg）
        "DELETE FROM public.evidence WHERE run_id IN (SELECT run_id FROM public.analysis_run WHERE public_id LIKE 'TESTDG%' OR created_by = 'pytest-m1dg' OR incident_id IN (SELECT incident_id FROM public.incident WHERE biz_no LIKE 'TESTDG%' OR created_by = 'pytest-m1dg'))",
        "DELETE FROM public.analysis_run WHERE public_id LIKE 'TESTDG%' OR created_by = 'pytest-m1dg' OR incident_id IN (SELECT incident_id FROM public.incident WHERE biz_no LIKE 'TESTDG%' OR created_by = 'pytest-m1dg')",
        "DELETE FROM job_attempt WHERE job_id IN (SELECT job_id FROM job WHERE business_key LIKE 'diagnosis:TESTDG%' OR created_by = 'pytest-m1dg')",
        "DELETE FROM job WHERE business_key LIKE 'diagnosis:TESTDG%' OR created_by = 'pytest-m1dg'",
        "DELETE FROM metric_sample WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTDG%')",
        "DELETE FROM metric_aggregate WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTDG%')",
        "DELETE FROM metric_definition WHERE name LIKE 'TESTDG%'",
        "DELETE FROM rule_rule_deps WHERE rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTDG%') OR depends_on_rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTDG%')",
        "DELETE FROM rule_version WHERE code LIKE 'TESTDG%' OR created_by = 'pytest-m1dg'",
        "DELETE FROM rule_set WHERE name LIKE 'TESTDG%' OR created_by = 'pytest-m1dg'",
        "DELETE FROM public.incident WHERE biz_no LIKE 'TESTDG%' OR public_id LIKE 'TESTDG%' OR created_by = 'pytest-m1dg'",
        # M1-WO 工单域（TESTWO / pytest-m1wo）：工单行经 incident(TESTWO) 反查清理
        "DELETE FROM work_order_update WHERE work_order_id IN (SELECT work_order_id FROM work_order WHERE incident_id IN (SELECT incident_id FROM incident WHERE biz_no LIKE 'TESTWO%' OR public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo') OR created_by = 'pytest-m1wo')",
        "DELETE FROM outbox WHERE operation_key LIKE '%TESTWO-%' OR operation_key LIKE 'TESTWO%' OR public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo' OR destination IN (SELECT biz_no FROM work_order WHERE incident_id IN (SELECT incident_id FROM incident WHERE biz_no LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'))",
        "DELETE FROM work_order WHERE incident_id IN (SELECT incident_id FROM incident WHERE biz_no LIKE 'TESTWO%' OR public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo') OR created_by = 'pytest-m1wo'",
        "DELETE FROM ticket_target WHERE target_code LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'",
        # M1-PRB 探针域（TESTPRB / pytest-m1prb）
        "DELETE FROM probe_report WHERE probe_id IN (SELECT probe_id FROM probe WHERE public_id LIKE 'TESTPRB%' OR created_by = 'pytest-m1prb') OR created_by LIKE 'probe:TESTPRB%'",
        "DELETE FROM probe_credential WHERE probe_id IN (SELECT probe_id FROM probe WHERE public_id LIKE 'TESTPRB%' OR created_by = 'pytest-m1prb') OR created_by = 'pytest-m1prb'",
        "DELETE FROM probe_upgrade_history WHERE probe_id IN (SELECT probe_id FROM probe WHERE public_id LIKE 'TESTPRB%' OR created_by = 'pytest-m1prb')",
        "DELETE FROM incident_alert WHERE alert_episode_id IN (SELECT episode_id FROM alert_episode WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'probe:TESTPRB%') OR created_by = 'pytest-m1prb')",
        "DELETE FROM delivery_processing WHERE delivery_id IN (SELECT delivery_id FROM alert_delivery WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'probe:TESTPRB%'))",
        "DELETE FROM alert_receive_log WHERE request_id LIKE 'probe-TESTPRB%' OR source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'probe:TESTPRB%')",
        "DELETE FROM alert_episode WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'probe:TESTPRB%')",
        "DELETE FROM alert_delivery WHERE source_id IN (SELECT source_id FROM alert_source WHERE code LIKE 'probe:TESTPRB%')",
        "DELETE FROM alert_source WHERE code LIKE 'probe:TESTPRB%' OR created_by = 'pytest-m1prb' OR name LIKE '%TESTPRB%'",
        "DELETE FROM audit_log WHERE event_code LIKE 'probe_%' AND subject_id LIKE 'TESTPRB%'",
        "DELETE FROM probe WHERE public_id LIKE 'TESTPRB%' OR created_by = 'pytest-m1prb'",
        "DELETE FROM biz_no_seq WHERE prefix = 'PRB'",
        # M1-AS/RL 资产/图谱/发布域（TESTAS / pytest-m1as；先删子表与指针/历史）
        "DELETE FROM asset_alias WHERE asset_id IN (SELECT asset_id FROM asset WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as')",
        "DELETE FROM asset_match_pending WHERE resolved_asset_id IN (SELECT asset_id FROM asset WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as') OR source_type LIKE 'TESTAS%' OR created_by = 'pytest-m1as'",
        "DELETE FROM asset WHERE public_id LIKE 'TESTAS%' OR source_type LIKE 'TESTAS%' OR created_by = 'pytest-m1as'",
        "DELETE FROM release_activation_history WHERE release_id IN (SELECT release_id FROM release_record WHERE object_type = 'GRAPH' AND object_ref IN (SELECT CAST(build_id AS VARCHAR) FROM graph_build WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as')) OR created_by = 'pytest-m1as' OR object_type = 'TESTAS'",
        "DELETE FROM release_active_pointer WHERE release_id IN (SELECT release_id FROM release_record WHERE object_type = 'GRAPH' AND object_ref IN (SELECT CAST(build_id AS VARCHAR) FROM graph_build WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as')) OR created_by = 'pytest-m1as' OR object_type = 'TESTAS'",
        "DELETE FROM release_record WHERE object_type = 'GRAPH' AND object_ref IN (SELECT CAST(build_id AS VARCHAR) FROM graph_build WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as') OR created_by = 'pytest-m1as' OR object_type = 'TESTAS'",
        "DELETE FROM graph_build WHERE public_id LIKE 'TESTAS%' OR created_by = 'pytest-m1as'",
        "DELETE FROM biz_no_seq WHERE prefix = 'BLD'",
        "DELETE FROM audit_log WHERE created_by = 'pytest-m1as' OR event_code IN ('release_activated', 'release_rolled_back', 'graph_build_ready', 'graph_build_failed') AND subject_id LIKE 'TESTAS%'",
        "DELETE FROM public.evidence WHERE run_id IN (SELECT run_id FROM public.analysis_run WHERE public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo' OR incident_id IN (SELECT incident_id FROM public.incident WHERE biz_no LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'))",
        "DELETE FROM public.analysis_run WHERE public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo' OR incident_id IN (SELECT incident_id FROM public.incident WHERE biz_no LIKE 'TESTWO%' OR created_by = 'pytest-m1wo')",
        "DELETE FROM job_attempt WHERE job_id IN (SELECT job_id FROM job WHERE business_key LIKE 'diagnosis:TESTWO%' OR created_by = 'pytest-m1wo')",
        "DELETE FROM job WHERE business_key LIKE 'diagnosis:TESTWO%' OR created_by = 'pytest-m1wo'",
        "DELETE FROM metric_sample WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTWO%')",
        "DELETE FROM metric_aggregate WHERE metric_id IN (SELECT metric_id FROM metric_definition WHERE name LIKE 'TESTWO%')",
        "DELETE FROM metric_definition WHERE name LIKE 'TESTWO%'",
        "DELETE FROM rule_rule_deps WHERE rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTWO%') OR depends_on_rule_version_id IN (SELECT rule_version_id FROM rule_version WHERE code LIKE 'TESTWO%')",
        "DELETE FROM rule_version WHERE code LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'",
        "DELETE FROM rule_set WHERE name LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'",
        "DELETE FROM public.incident WHERE biz_no LIKE 'TESTWO%' OR public_id LIKE 'TESTWO%' OR created_by = 'pytest-m1wo'",
        "DELETE FROM audit_log WHERE created_by = 'pytest-m1wo' OR event_code = 'work_order_transition'",
        "DELETE FROM biz_no_seq WHERE prefix = 'TCK'",
    ]
    with kingbase_engine.begin() as conn:
        for stmt in stmts:
            table = stmt.split("FROM")[1].split("WHERE")[0].strip().split(".", 1)[-1]
            exists = conn.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = :t"
                ),
                {"t": table},
            ).scalar()
            if exists:
                conn.execute(text(stmt))
