"""M2-E2E-01 撤权隔离 E2E（v1.3 用例 1 对齐；真金仓 + 真 Redis + 真 MinIO + 真 Milvus）。

双用户 A/B：知识集 KS 经 resource_grant(KNOWLEDGE_SET, DATA 维) 授予 A、B →
上传文档入 KS 走管道 PUBLISHED → A 检索命中 → 撤销 A 的 grant
（AuthorizationService.revoke_grant，perm_version+1）→
- A 在途 run（旧会话）SSE 投递受限事件时被 RevocationGuard 中停：
  run.canceled reason=PERMISSION_REVOKED，事件截断（无 run.completed）；
- A 新检索 0 命中（数据范围收缩）；
- B 检索仍命中且 perm_version 不变。
- A 的知识附件下载被拒，B 仍可下载原件。
"""

from __future__ import annotations

import time
import uuid

import pytest
from sqlalchemy import text

from tests import m2ac_common as common

pytestmark = pytest.mark.usefixtures("kingbase_engine")


@pytest.fixture(autouse=True)
def _cleanup(kingbase_engine):
    common.cleanup(kingbase_engine)
    collections: list[str] = []
    yield collections
    common.cleanup(kingbase_engine, collections=collections)


@pytest.fixture()
def collection(_cleanup) -> str:
    name = f"embed_TESTE2E_{uuid.uuid4().hex[:10]}"
    _cleanup.append(name)
    return name


class _Env:
    pass


@pytest.fixture()
def e2e(sessionmaker_, kingbase_engine):
    import redis as redis_lib

    from backend.agent.memory.manager import MemoryManager
    from backend.agent.runtime.runtime import AgentRuntime
    from backend.agent.sse.bus import SseBus
    from backend.agent.tools.executor import ToolExecutor, bind_default_tools, declare_default_tools
    from backend.agent.tools.registry import ToolRegistry
    from backend.core.modules.assistant.service import assistant_config_contract_impl
    from backend.shared import contracts

    redis = redis_lib.Redis.from_url(common.REDIS_URL, decode_responses=True)
    common.clean_redis(redis)

    env = _Env()
    env.sm = sessionmaker_
    env.engine = kingbase_engine
    env.model = common.FakeModel()
    env.model.chunks = ["第一", "第二", "第三", "第四", "第五", "第六"]
    env.model.delay_s = 0.5
    common.bind_real(env)
    contracts.bind_contract_impl("model", env.model)
    contracts.bind_contract_impl("incident", common.FakeIncident())
    contracts.bind_contract_impl("metric", common.FakeMetric())
    contracts.bind_assistant_config(assistant_config_contract_impl)

    registry = ToolRegistry()
    declare_default_tools(registry)
    bind_default_tools(registry)
    executor = ToolExecutor(registry, sessionmaker_)
    memory = MemoryManager(sessionmaker_, redis)
    env.runtime = AgentRuntime(sessionmaker_, SseBus(redis_client=redis, ttl_s=600),
                               executor, memory, redis)
    env.api = common.build_app()
    yield env
    common.clean_redis(redis)
    from backend.shared.security import perm_cache

    perm_cache.clear()


def _perm_version(engine, user_id: int) -> int:
    with engine.connect() as conn:
        return int(conn.execute(
            text("SELECT perm_version FROM public.sys_user WHERE sys_user_id = :u"),
            {"u": user_id},
        ).scalar_one())


def _document_state(engine, version_id: int) -> tuple:
    with engine.connect() as conn:
        params = {"id": version_id}
        version = conn.execute(text(
            "SELECT status, revision, active_document_id FROM document_version "
            "WHERE doc_version_id = :id"), params).one()
        chunks = conn.execute(text(
            "SELECT chunk_id, vector_state, updated_at FROM chunk "
            "WHERE document_version_id = :id ORDER BY chunk_id"), params).all()
        memberships = conn.execute(text(
            "SELECT ks_id, status, updated_at FROM knowledge_set_member "
            "WHERE document_version_id = :id ORDER BY ks_id"), params).all()
    return version, chunks, memberships


def test_revocation_isolation(e2e, collection) -> None:
    """撤权隔离（v1.3 用例 1）：旧会话截断 / A 新检索 0 命中 / B 不受影响。

    覆盖知识原件下载和 SSE 重播时的撤权复验。
    """
    from backend.core.modules.assistant.service import RetrievalPort
    from backend.core.modules.authorization.service import AuthorizationService
    from backend.shared import contracts

    # ---- 造数：KS + 文档 PUBLISHED + A/B 双用户授权 ----
    with e2e.sm() as s, s.begin():
        ks_id = common.new_ks(s, "TESTE2E-set-iso")
    attachment_id = common.upload_and_publish(ks_id, collection)
    from backend.core.modules.assistant.service import AssistantService

    service = AssistantService()
    config = service.save_draft(
        name=f"TESTE2E-{uuid.uuid4().hex[:8]}", capability_routes={},
        knowledge_set_ids=[ks_id], tool_enabled={"knowledge.search": True},
        tool_set_id=service.list_tool_sets()[0]["tool_set_id"], operator=common.CREATOR)
    service.publish(config["config_id"], operator=common.CREATOR)
    uid_a, jti_a = common.make_user(e2e.engine, "TESTE2E-userA", common.CHAT_PERMS)
    uid_b, jti_b = common.make_user(e2e.engine, "TESTE2E-userB", common.CHAT_PERMS)
    grant_a = common.grant_ks(uid_a, ks_id)
    common.grant_ks(uid_b, ks_id)
    tok_a = common.mint_token(uid_a, jti_a)
    tok_b = common.mint_token(uid_b, jti_b)
    pv_a_before = _perm_version(e2e.engine, uid_a)
    pv_b_before = _perm_version(e2e.engine, uid_b)
    document_before = _document_state(e2e.engine, attachment_id)

    # 撤权前：A、B 检索均命中
    port = RetrievalPort()
    query = {"query": "ODB-2001 连接池耗尽", "knowledge_set_ids": [ks_id]}
    result_a = port.search(query, tok_a)
    assert result_a["total"] >= 1
    assert result_a["citations"][0]["document_version_id"] == attachment_id
    assert port.search(query, tok_b)["total"] >= 1
    path = f"/api/v1/knowledge/attachments/{attachment_id}"
    headers_a = {"Authorization": f"Bearer {tok_a}"}
    headers_b = {"Authorization": f"Bearer {tok_b}"}
    download = e2e.api.get(path, headers=headers_a)
    assert download.status_code == 200
    assert download.content == common.MD_DOC.encode("utf-8")

    # ---- A 发起 QA run（慢模型保证在途窗口），随后撤销 A 的 grant ----
    sess = common.make_session(e2e.sm, uid_a, prefix="TESTE2E")
    conversation = contracts.contract_impl("conversation")
    from backend.shared.common.errors import ApiError

    initial = conversation.append_user_message(sess, "prior-request", "历史提问", "")
    duplicate = conversation.append_user_message(sess, "prior-request", "历史提问", "")
    assert duplicate == {**initial, "duplicate": True}
    with pytest.raises(ApiError) as conflict:
        conversation.append_user_message(sess, "prior-request", "不同提问", "")
    assert conflict.value.code == "COMMON-1409"
    conversation.append_message(sess, "assistant", {
        "text": "历史知识内容", "perm_version": pv_a_before,
    }, "prior-run")
    history = f"/api/v1/conversations/{sess}/messages"
    history_before = e2e.api.get(history, headers=headers_a)
    assert history_before.status_code == 200
    assert history_before.json()["data"][0]["content"] == "历史知识内容"
    assert e2e.api.get(history, headers=headers_b).status_code == 403
    resp = e2e.api.post(
        f"/api/v1/conversations/{sess}/messages",
        json={"message": "ODB-2001 连接池耗尽怎么处理",
              "client_message_id": f"cm-{uuid.uuid4().hex[:12]}", "capability": "QA"},
        headers={"Authorization": f"Bearer {tok_a}"},
    )
    assert resp.status_code == 202, resp.text
    run_id = resp.json()["run_id"]
    deadline = time.monotonic() + 10
    while not any(event.event == "text.delta" for event in e2e.runtime.bus.replay(run_id, 0)):
        assert time.monotonic() < deadline, "撤权前应开始输出流式正文"
        time.sleep(0.05)
    AuthorizationService().revoke_grant(int(grant_a), operator=common.CREATOR)

    # ---- ① 旧会话：RevocationGuard 中停，CANCELED(PERMISSION_REVOKED) ----
    assert common.wait_terminal(e2e.sm, run_id) == "CANCELED"
    with e2e.sm() as s:
        row = s.execute(text(
            "SELECT cancel_reason, status FROM agent_run WHERE public_id = :p"),
            {"p": run_id}).one()
    assert row.status == "CANCELED" and row.cancel_reason == "PERMISSION_REVOKED"
    evs = common.pull_events(e2e.api, sess, tok_a)
    names = [e["event"] for e in evs]
    assert "run.canceled" in names and "run.completed" not in names
    canceled = [e for e in evs if e["event"] == "run.canceled"][0]
    assert canceled["data"]["reason"] == "PERMISSION_REVOKED"
    deltas = [event for event in e2e.runtime.bus.replay(run_id, 0)
              if event.event == "text.delta"]
    assert 0 < len(deltas) < 6, f"旧会话应截断：{len(deltas)}"
    assert "text.delta" not in names and "citations.ready" not in names
    replay = e2e.api.get(f"/api/v1/runs/{run_id}/events", headers=headers_a)
    assert replay.status_code == 200
    assert "event: run.canceled" in replay.text and "event: text.delta" not in replay.text
    for headers in (headers_a, headers_b):
        assert e2e.api.get(f"/api/v1/runs/{run_id}", headers=headers).status_code == 403
    forbidden = e2e.api.get(f"/api/v1/conversations/{sess}/events", headers=headers_b)
    assert forbidden.status_code == 403
    forbidden = e2e.api.post(f"/api/v1/runs/{run_id}/cancel", headers=headers_b)
    assert forbidden.status_code == 403

    # ---- ② A 新检索 0 命中（数据范围收缩） + perm_version 已递增 ----
    out_a = port.search(query, tok_a)
    assert out_a["total"] == 0 and out_a["knowledge_set_scope"] == []
    assert _perm_version(e2e.engine, uid_a) == pv_a_before + 1
    history_after = e2e.api.get(history, headers=headers_a)
    assert history_after.status_code == 200
    assert all(message["role"] != "assistant" for message in history_after.json()["data"])

    # ---- ③ B 检索仍命中且 perm_version 不变 ----
    out_b = port.search(query, tok_b)
    assert out_b["total"] >= 1
    assert _perm_version(e2e.engine, uid_b) == pv_b_before
    denied = e2e.api.get(path, headers=headers_a)
    assert denied.status_code == 403 and denied.json()["code"] == "AUTH-1403"
    download_b = e2e.api.get(path, headers=headers_b)
    assert download_b.status_code == 200 and download_b.content == download.content
    assert _document_state(e2e.engine, attachment_id) == document_before
    with e2e.engine.connect() as conn:
        revoked_grants = conn.execute(text(
            "SELECT subject_id, object_id FROM audit_log "
            "WHERE event_code = 'authz_grant_changed' AND object_id = :grant "
            "AND detail_json->>'action' = 'revoke'"), {"grant": str(grant_a)}).all()
    from backend.core.modules.authorization.service import AuthorizationService

    role_id = AuthorizationService().user_role_ids(uid_a)[0]
    assert revoked_grants == [(str(role_id), str(grant_a))]

    e2e.runtime.bus._client().delete(e2e.runtime.bus.key(run_id))
    expired = e2e.api.get(f"/api/v1/runs/{run_id}/events", headers=headers_a)
    assert "event: run.interrupted" in expired.text and "AGENT-1420" in expired.text


def test_first_message_reuses_conversation_and_run(e2e, monkeypatch) -> None:
    from backend.agent.runtime.runtime import AgentRuntime
    e2e.model.delay_s = 0
    configuration = {"capability_routes": {"GENERATION": "old-route"}}
    from backend.shared.contracts import contracts as contract_registry

    monkeypatch.setitem(contract_registry._contract_impls, "authorized_assistant", lambda user_id: configuration)
    execute = AgentRuntime._execute_thread

    def publish_during_dispatch(self, *args, **kwargs):
        configuration["capability_routes"]["GENERATION"] = "new-route"
        return execute(self, *args, **kwargs)

    monkeypatch.setattr(AgentRuntime, "_execute_thread", publish_during_dispatch)
    uid, jti = common.make_user(e2e.engine, "TESTE2E-first", common.CHAT_PERMS)
    headers = {"Authorization": f"Bearer {common.mint_token(uid, jti)}"}
    path = "/api/v1/assistants/default/messages"
    body = {"message": "首次对话", "client_message_id": "first-message", "capability": "GENERATION"}
    first = e2e.api.post(path, json=body, headers=headers)
    assert first.status_code == 202, first.text
    original = first.json()["data"]
    assert common.wait_terminal(e2e.sm, original["run_id"]) == "SUCCEEDED"
    replay = e2e.api.post(path, json=body, headers=headers)
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"] == {**original, "duplicate": True}
    conflict = e2e.api.post(path, json={**body, "message": "不同提问"}, headers=headers)
    assert conflict.status_code == 409 and conflict.json()["code"] == "COMMON-1409"
    next_response = e2e.api.post(path, json={**body, "client_message_id": "follow-up",
                                           "conversation_id": original["conversation_id"]}, headers=headers)
    assert next_response.status_code == 202, next_response.text
    assert common.wait_terminal(e2e.sm, next_response.json()["data"]["run_id"]) == "SUCCEEDED"
    assert e2e.model.route_keys == ["old-route", "new-route"]
    configuration["tool_enabled"] = {"incident.search": False}
    disabled = e2e.api.post(path, json={**body, "client_message_id": "disabled-tool", "capability": "RCA",
                                      "conversation_id": original["conversation_id"]}, headers=headers)
    assert disabled.status_code == 202, disabled.text
    disabled_run = disabled.json()["data"]["run_id"]
    assert common.wait_terminal(e2e.sm, disabled_run) == "FAILED"
    details = e2e.api.get(f"/api/v1/runs/{disabled_run}", headers=headers).json()["data"]
    assert details["tools"][0]["error_code"] == "TOOL-1403"


def test_agent_dimension_requires_agent_chat(e2e, collection) -> None:
    """AC-02 智能体维度：无 agent:chat 权限 → 发消息 AUTH-1403（403）。

    工具维度（AG-04，ToolExecutor required_permissions）已有用例覆盖
    （tests/test_m2_agent_runtime.py::test_tool_forbidden_audited）。
    """
    from backend.core.modules.assistant.service import assistant_config_contract_impl
    from backend.shared import contracts

    with e2e.sm() as s, s.begin():
        ks_id = common.new_ks(s, "TESTE2E-set-chatdim")
    contracts.bind_assistant_config(assistant_config_contract_impl)
    uid_c, jti_c = common.make_user(e2e.engine, "TESTE2E-userC",
                                    ["knowledge:read"])   # 缺 agent:chat
    common.grant_ks(uid_c, ks_id)
    tok_c = common.mint_token(uid_c, jti_c)
    sess = common.make_session(e2e.sm, uid_c, prefix="TESTE2E")
    resp = e2e.api.post(
        f"/api/v1/conversations/{sess}/messages",
        json={"message": "x", "client_message_id": f"cm-{uuid.uuid4().hex[:12]}",
              "capability": "QA"},
        headers={"Authorization": f"Bearer {tok_c}"},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "AUTH-1403"
