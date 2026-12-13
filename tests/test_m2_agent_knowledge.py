"""M2-KN-01 / M2-AG-01 / M2-AG-02 集成单测（真金仓；TESTM2 前缀清理）。

覆盖：m2 迁移表结构与约束、agent 王国模型 CRUD（agent_run/agent_node_run/
tool_invocation/candidate_set/session_state）、knowledge 域模型 CRUD
（knowledge_document/document_version/chunk/chunk_term/knowledge_set/
knowledge_set_member）、AuthContext 契约解析。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

pytestmark = pytest.mark.usefixtures("kingbase_engine")


def _m2(engine) -> set[str]:
    from sqlalchemy import inspect

    return set(inspect(engine).get_table_names())


# ---- 清理（TESTM2 前缀，先子后父） ------------------------------------------

@pytest.fixture(autouse=True)
def _cleanup_m2(kingbase_engine):
    yield
    stmts = [
        "DELETE FROM knowledge_set_member WHERE ks_id IN (SELECT ks_id FROM knowledge_set WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2')",
        "DELETE FROM chunk_term WHERE chunk_id IN (SELECT chunk_id FROM chunk WHERE document_version_id IN (SELECT doc_version_id FROM document_version WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'))",
        "DELETE FROM chunk WHERE document_version_id IN (SELECT doc_version_id FROM document_version WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2')",
        "DELETE FROM document_version WHERE public_id LIKE 'TESTM2%' OR document_id IN (SELECT doc_id FROM knowledge_document WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2') OR created_by = 'pytest-m2'",
        "DELETE FROM knowledge_set WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'",
        "DELETE FROM knowledge_document WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'",
        "DELETE FROM tool_invocation WHERE run_id IN (SELECT run_id FROM agent_run WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2') OR created_by = 'pytest-m2'",
        "DELETE FROM agent_node_run WHERE run_id IN (SELECT run_id FROM agent_run WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2') OR created_by = 'pytest-m2'",
        "DELETE FROM candidate_set WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'",
        "DELETE FROM agent_run WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'",
        "DELETE FROM session_state WHERE public_id LIKE 'TESTM2%' OR created_by = 'pytest-m2'",
    ]
    with kingbase_engine.begin() as conn:
        for stmt in stmts:
            conn.execute(text(stmt))


def _pub() -> str:
    return f"TESTM2{uuid.uuid4().hex[:14]}"


# ---- 迁移结构 ----------------------------------------------------------------

def test_m2_tables_exist(kingbase_engine) -> None:
    tables = _m2(kingbase_engine)
    for t in (
        "agent_run", "agent_node_run", "tool_invocation", "candidate_set",
        "knowledge_document", "document_version", "chunk", "chunk_term",
        "knowledge_set", "knowledge_set_member",
    ):
        assert t in tables, f"缺少 M2 表 {t}"


def test_m2_constraints(kingbase_engine) -> None:
    from sqlalchemy import inspect

    insp = inspect(kingbase_engine)
    ux = {tuple(i["column_names"]) for i in insp.get_indexes("document_version")}
    assert ("document_id", "version") in ux
    assert {tuple(i["column_names"]) for i in insp.get_indexes("chunk")} >= {
        ("document_version_id", "seq")
    }
    pk = {c["name"] for c in insp.get_columns("chunk_term")}
    assert {"chunk_id", "term"} <= pk
    member_ux = {tuple(i["column_names"]) for i in insp.get_indexes("knowledge_set_member")}
    assert ("ks_id", "document_version_id") in member_ux
    fks = insp.get_foreign_keys("tool_invocation")
    assert any(fk["referred_table"] == "agent_run" for fk in fks)


# ---- agent 王国模型 CRUD ------------------------------------------------------

def test_agent_run_crud(sessionmaker_) -> None:
    from backend.agent.models import AgentNodeRun, AgentRun, ToolInvocation

    pub = _pub()
    with sessionmaker_() as s, s.begin():
        run = AgentRun(public_id=pub, capability="QA", status="RUNNING", perm_version=3,
                       sse_last_seq=2, request_id="req-m2-test", created_by="pytest-m2")
        s.add(run)
        s.flush()
        s.add(AgentNodeRun(run_id=run.run_id, node_id="retrieval", attempt=1,
                           status="SUCCEEDED", duration_ms=42, created_by="pytest-m2"))
        s.add(ToolInvocation(run_id=run.run_id, tool_name="incident.search",
                             contract_method="search_incidents",
                             required_permissions_json=["incident:read"],
                             status="SUCCEEDED", latency_ms=88,
                             summary_text="命中 3 个事件", created_by="pytest-m2"))
    with sessionmaker_() as s:
        run = s.execute(select(AgentRun).where(AgentRun.public_id == pub)).scalar_one()
        assert run.status == "RUNNING" and run.sse_last_seq == 2 and run.request_id == "req-m2-test"
        nodes = s.execute(select(AgentNodeRun).where(AgentNodeRun.run_id == run.run_id)).scalars().all()
        assert len(nodes) == 1 and nodes[0].duration_ms == 42
        tools = s.execute(select(ToolInvocation).where(ToolInvocation.run_id == run.run_id)).scalars().all()
        assert tools[0].contract_method == "search_incidents"
        run.status = "SUCCEEDED"
        run.finished_at = run.started_at
        s.commit()


def test_candidate_set_and_session_state(sessionmaker_) -> None:
    from datetime import datetime, timedelta, timezone

    from backend.agent.models import CandidateSet, SessionState

    pub, cs_pub = _pub(), _pub()
    now = datetime.now(timezone.utc)
    with sessionmaker_() as s, s.begin():
        sess = SessionState(public_id=pub, mode="AUTO", state_schema_version=1,
                            dynamic_state_json={"k": "v"}, last_active_at=now,
                            created_by="pytest-m2")
        s.add(sess)
        s.flush()
        s.add(CandidateSet(public_id=cs_pub, session_id=sess.session_id, kind="SELECT_ASSET",
                           options_json=[{"index": 1, "label": "db-01"}],
                           expires_at=now + timedelta(seconds=300), created_by="pytest-m2"))
    with sessionmaker_() as s:
        sess = s.execute(select(SessionState).where(SessionState.public_id == pub)).scalar_one()
        cs = s.execute(select(CandidateSet).where(CandidateSet.public_id == cs_pub)).scalar_one()
        assert cs.session_id == sess.session_id and cs.resolved_index is None
        assert cs.options_json[0]["label"] == "db-01"
        assert sess.mode == "AUTO" and sess.state_revision >= 1


def test_candidate_set_cas_resolve(sessionmaker_) -> None:
    """resolved_index CAS：第二次写入 0 行（06 §12.10）。"""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from backend.agent.models import CandidateSet

    cs_pub = _pub()
    now = datetime.now(timezone.utc)
    with sessionmaker_() as s, s.begin():
        s.add(CandidateSet(public_id=cs_pub, kind="CONFIRM", options_json=[{"index": 1}],
                           expires_at=now + timedelta(seconds=300), created_by="pytest-m2"))
    with sessionmaker_() as s, s.begin():
        cs = s.execute(select(CandidateSet).where(CandidateSet.public_id == cs_pub)).scalar_one()
        stmt = (update(CandidateSet)
                .where(CandidateSet.cs_id == cs.cs_id, CandidateSet.resolved_index.is_(None),
                       CandidateSet.expires_at > now)
                .values(resolved_index=1, resolved_at=now))
        assert s.execute(stmt).rowcount == 1
    with sessionmaker_() as s, s.begin():
        cs = s.execute(select(CandidateSet).where(CandidateSet.public_id == cs_pub)).scalar_one()
        stmt = (update(CandidateSet)
                .where(CandidateSet.cs_id == cs.cs_id, CandidateSet.resolved_index.is_(None))
                .values(resolved_index=2))
        assert s.execute(stmt).rowcount == 0  # 已解析，重复确认幂等
        assert cs.resolved_index == 1


# ---- knowledge 域模型 CRUD ----------------------------------------------------

def test_knowledge_crud(sessionmaker_) -> None:
    from backend.core.modules.knowledge.models import (
        Chunk,
        ChunkTerm,
        DocumentVersion,
        KnowledgeDocument,
        KnowledgeSet,
        KnowledgeSetMember,
    )

    doc_pub, ver_pub, ks_pub = _pub(), _pub(), _pub()
    with sessionmaker_() as s, s.begin():
        doc = KnowledgeDocument(public_id=doc_pub, title="M2 测试文档", doc_type="MD",
                                source="UPLOAD", environments_json=["prod"],
                                created_by="pytest-m2")
        s.add(doc)
        s.flush()
        ver = DocumentVersion(public_id=ver_pub, document_id=doc.doc_id, version=1,
                              status="INDEXING", process_step="INDEX",
                              active_document_id=doc.doc_id, created_by="pytest-m2")
        s.add(ver)
        s.flush()
        doc.current_version_id = ver.doc_version_id
        chunk = Chunk(document_version_id=ver.doc_version_id, seq=1,
                      content="根因：数据库连接池耗尽", token_count=10,
                      created_by="pytest-m2")
        s.add(chunk)
        s.flush()
        s.add(ChunkTerm(chunk_id=chunk.chunk_id, term="ERR-1205", term_kind="ERROR_CODE"))
        ks = KnowledgeSet(public_id=ks_pub, name=f"TESTM2-ks-{doc_pub}",
                          retriever_config_json={"vector_top_k": 5}, created_by="pytest-m2")
        s.add(ks)
        s.flush()
        s.add(KnowledgeSetMember(ks_id=ks.ks_id, document_version_id=ver.doc_version_id,
                                 created_by="pytest-m2"))
    with sessionmaker_() as s:
        ver = s.execute(select(DocumentVersion).where(DocumentVersion.public_id == ver_pub)).scalar_one()
        assert ver.status == "INDEXING" and ver.process_step == "INDEX"
        chunks = s.execute(select(Chunk).where(Chunk.document_version_id == ver.doc_version_id)).scalars().all()
        assert len(chunks) == 1 and chunks[0].seq == 1
        assert ver.active_document_id is not None  # 可空激活键：唯一活动版本
        members = s.execute(select(KnowledgeSetMember).where(
            KnowledgeSetMember.ks_id == s.execute(
                select(KnowledgeSet).where(KnowledgeSet.public_id == ks_pub)).scalar_one().ks_id
        )).scalars().all()
        assert len(members) == 1 and members[0].status == "ACTIVE"


# ---- AG-01 契约 ---------------------------------------------------------------

def test_auth_context_contract_unbound_rejects(monkeypatch) -> None:
    """未绑定 → AUTH-1403 拒绝（deny-only）。"""
    from backend.shared.common.errors import ApiError
    from backend.shared.contracts import contracts

    monkeypatch.setattr(contracts, "_authorization_impl", None)
    with pytest.raises(ApiError) as ei:
        contracts.resolve_auth_context("whatever")
    assert ei.value.code == "AUTH-1403"


def test_auth_context_contract_binds(monkeypatch) -> None:
    from backend.shared.contracts import contracts

    def _impl(run_token: str) -> contracts.AuthContext:
        assert run_token == "tok-1"
        return contracts.AuthContext(user_id=7, roles=("admin",),
                                     permission_codes=frozenset({"incident:read"}),
                                     perm_version=5)

    monkeypatch.setattr(contracts, "_authorization_impl", _impl)
    ctx = contracts.resolve_auth_context("tok-1")
    assert ctx.user_id == 7 and ctx.perm_version == 5 and "incident:read" in ctx.permission_codes


def test_authorization_service_resolve_auth_context(sessionmaker_, monkeypatch) -> None:
    """core.authorization 实现：真 JWT + 真库（建临时用户/角色/权限）。"""
    from backend.core.modules.authorization.service import AuthorizationService
    from backend.shared.contracts import contracts
    from backend.shared.security.deps import decode_token

    user_pub = _pub()
    with sessionmaker_() as s, s.begin():
        from sqlalchemy import text as _t

        row = s.execute(_t(
            "INSERT INTO public.sys_user (username, password_hash, display_name, status, perm_version, created_by) "
            "VALUES (:u, 'x', 'M2 契约测试', 'ACTIVE', 1, 'pytest-m2') RETURNING sys_user_id"
        ), {"u": user_pub}).scalar()
        user_id = int(row)
        role_id = int(s.execute(_t(
            "INSERT INTO public.sys_role (public_id, code, name, status, created_by) "
            "VALUES (:p, :c, 'M2 契约角色', 'ACTIVE', 'pytest-m2') RETURNING role_id"
        ), {"p": f"TESTM2{uuid.uuid4().hex[:14]}", "c": user_pub}).scalar())
        s.execute(_t("INSERT INTO public.sys_user_role (user_id, role_id) VALUES (:u, :r)"),
                  {"u": user_id, "r": role_id})
        s.execute(_t("INSERT INTO public.sys_role_permission (role_id, permission_code) VALUES (:r, :p)"),
                  {"r": role_id, "p": "incident:read"})
        # 会话吊销权威校验需要有效 sys_session（06 §3.8）
        from datetime import datetime, timedelta, timezone as _tz

        s.execute(_t(
            "INSERT INTO public.sys_session (user_id, token_jti, expires_at, created_by) "
            "VALUES (:u, :j, :e, 'pytest-m2')"),
            {"u": user_id, "j": f"m2-{user_pub}",
             "e": datetime.now(_tz.utc) + timedelta(minutes=30)})
    monkeypatch.setattr(contracts, "_authorization_impl", None)  # 隔离全局绑定
    try:
        import jwt as pyjwt

        from backend.settings import get_settings

        token = pyjwt.encode(
            {"user_id": user_id, "perm_version": 1, "jti": f"m2-{user_pub}"},
            get_settings().jwt_secret, algorithm="HS256")
        svc = AuthorizationService()
        ctx = svc.resolve_auth_context(token)
        assert isinstance(ctx, contracts.AuthContext)
        assert ctx.user_id == user_id and ctx.perm_version == 1
        assert "incident:read" in ctx.permission_codes
        # 解码校验自洽
        assert decode_token(token)["user_id"] == user_id
    finally:
        with sessionmaker_() as s, s.begin():
            from sqlalchemy import text as _t

            s.execute(_t("DELETE FROM public.sys_session WHERE token_jti = :j"), {"j": f"m2-{user_pub}"})
            s.execute(_t("DELETE FROM public.sys_user_role WHERE user_id = :u"), {"u": user_id})
            s.execute(_t("DELETE FROM public.sys_role_permission WHERE role_id = :r"), {"r": role_id})
            s.execute(_t("DELETE FROM public.resource_grant WHERE subject_type='ROLE' AND subject_id=:r"), {"r": role_id})
            s.execute(_t("DELETE FROM public.sys_role WHERE role_id = :r"), {"r": role_id})
            s.execute(_t("DELETE FROM public.sys_user WHERE sys_user_id = :u"), {"u": user_id})
