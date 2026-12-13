"""服务授权管理面（金仓实库；前缀 TESTSA / 操作者 pytest-sa）。

覆盖：目录聚合、用户/角色主体的全量替换、知识集/工具集/智能体资源校验、
差异撤销与 perm_version 传播、单条撤销、401。
数据源和资产使用独立授权维度。
"""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.core.api.v1.service_authorization import router as sa_router
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.persistence.base import transactional
from backend.shared.security import perm_cache
from backend.shared.security.deps import set_authorization_resolver

pytestmark = pytest.mark.usefixtures("kingbase_engine")

OPERATOR = "pytest-sa"
GRANTED = {"authorization:manage"}


def _token() -> str:
    from backend.settings import get_settings

    cfg = get_settings()
    now = int(time.time())
    return jwt.encode(
        {"user_id": 1, "perm_version": 1, "username": OPERATOR,
         "jti": f"t-{uuid.uuid4().hex[:8]}", "iat": now, "exp": now + 600},
        cfg.jwt_secret, algorithm=cfg.jwt_algorithm,
    )


def _hdr() -> dict:
    return {"Authorization": f"Bearer {_token()}"}


@pytest.fixture()
def client():
    def _resolver(claims):  # noqa: ANN001, ANN202
        return perm_cache.PermSnapshot(
            user_id=int(claims.get("user_id", 0)),
            perm_version=int(claims.get("perm_version", 0)),
            permission_codes=frozenset(GRANTED),
        )

    app = FastAPI()
    app.include_router(sa_router, prefix="/api/v1")

    @app.exception_handler(ApiError)
    async def _handler(request, exc):  # noqa: ANN001, ANN202
        return JSONResponse(status_code=exc.status_code, content=exc.envelope())

    set_authorization_resolver(_resolver)
    perm_cache.clear()
    try:
        yield TestClient(app, raise_server_exceptions=True)
    finally:
        set_authorization_resolver(None)
        perm_cache.clear()


def _sfx() -> str:
    return uuid.uuid4().hex[:8]


def _run(fn):
    @transactional()
    def _inner():
        from backend.shared.persistence.base import current_session

        return fn(current_session())

    return _inner()


def _seed(sessionmaker_) -> dict:
    from backend.core.modules.assistant.models import AssistantConfig
    from backend.core.modules.assistant.service import AssistantService
    from backend.core.modules.authorization.service import AuthorizationService
    from backend.core.modules.identity.service import IdentityService
    from backend.core.modules.knowledge.service import KnowledgeService

    sfx = _sfx()
    user_id = _run(lambda s: IdentityService().create_user(
        username=f"TESTSA-u-{sfx}", display_name="服务授权测试用户",
        password="Passw0rd!123", operator=OPERATOR))
    role_id = _run(lambda s: AuthorizationService().create_role(
        code=f"TESTSA_role_{sfx}", name=f"TESTSA 角色 {sfx}", operator=OPERATOR))
    ks_id = _run(lambda s: KnowledgeService().create_knowledge_set(
        s, name=f"TESTSA-ks-{sfx}", created_by=OPERATOR))["ks_id"]

    tool_set = _run(lambda s: AssistantService().create_tool_set(
        name=f"TESTSA-tools-{sfx}", tools=["incident.get"], operator=OPERATOR))

    def _config(s):
        cfg = AssistantConfig(
            public_id=new_public_id(), name=f"TESTSA-cfg-{sfx}",
            capability_routes_json={}, knowledge_set_ids=[], tool_enabled_json={},
            status="DRAFT", created_by=OPERATOR, updated_by=OPERATOR,
        )
        s.add(cfg)
        s.flush()
        return int(cfg.config_id)

    config_id = _run(_config)
    return {
        "sfx": sfx, "user_id": user_id, "role_id": role_id, "ks_id": ks_id,
        "tool_set_id": int(tool_set["tool_set_id"]), "config_id": config_id,
    }


def _perm_version(user_id: int) -> int:
    from backend.core.modules.authorization.models import SysUserRef
    from backend.shared.persistence.base import current_session

    @transactional()
    def _read() -> int:
        session = current_session()
        return int(session.get(SysUserRef, int(user_id)).perm_version)

    return _read()


def test_catalog_and_role_grants(client, sessionmaker_):
    seed = _seed(sessionmaker_)
    api = client

    catalog = api.get("/api/v1/service-authorizations/catalog", headers=_hdr())
    assert catalog.status_code == 200, catalog.text
    body = catalog.json()["data"]
    assert body["subjects"]["users"] == []
    assert any(r["role_id"] == seed["role_id"] for r in body["subjects"]["roles"])
    assert any(k["ks_id"] == seed["ks_id"] for k in body["resources"]["knowledge_sets"])
    assert any(t["tool_set_id"] == seed["tool_set_id"]
               for t in body["resources"]["tool_sets"])
    assert any(c["config_id"] == seed["config_id"] for c in body["resources"]["assistants"])
    dims = {d["resource_type"]: d for d in body["dimensions"]}
    assert dims["KNOWLEDGE_SET"]["enforced"] is True
    assert dims["ASSET"]["enforced"] is True
    assert dims["DATASOURCE"]["enforced"] is True
    assert dims["TOOL_SET"]["enforced"] is True
    assert dims["ASSISTANT"]["enforced"] is True
    from backend.core.modules.authorization.service import AuthorizationService

    AuthorizationService().assign_role(seed["user_id"], seed["role_id"])

    before = _perm_version(seed["user_id"])
    put = api.put(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr(),
        json={
            "knowledge_set_ids": [seed["ks_id"]],
            "tool_set_ids": [seed["tool_set_id"]],
            "assistant_ids": [seed["config_id"]],
        })
    assert put.status_code == 200, put.text
    result = put.json()["data"]
    assert result["added"] == 3  # 知识集 + 工具集 + 智能体
    assert result["revoked"] == 0
    detail = result["authorization"]
    assert [k["ks_id"] for k in detail["knowledge_sets"]] == [seed["ks_id"]]
    assert detail["tool_sets"][0]["tool_set_id"] == seed["tool_set_id"]
    assert detail["assistants"][0]["config_id"] == seed["config_id"]

    assert _perm_version(seed["user_id"]) > before

    # 未提交的维度保持不变（增量保存）
    kept = api.put(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr(),
        json={"knowledge_set_ids": [seed["ks_id"]]})
    assert kept.status_code == 200, kept.text
    r2 = kept.json()["data"]
    assert r2["kept"] == 1 and r2["revoked"] == 0 and r2["changed"] is False
    d2 = r2["authorization"]
    assert len(d2["tool_sets"]) == 1 and len(d2["assistants"]) == 1

    # 显式传空数组才清空该维度
    replaced = api.put(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr(),
        json={"knowledge_set_ids": [seed["ks_id"]],
              "tool_set_ids": [], "assistant_ids": []})
    assert replaced.status_code == 200, replaced.text
    r3 = replaced.json()["data"]
    assert r3["kept"] == 1 and r3["revoked"] == 2
    d3 = r3["authorization"]
    assert d3["tool_sets"] == [] and d3["assistants"] == []
    assert len(d3["knowledge_sets"]) == 1

    listing = api.get("/api/v1/service-authorizations", headers=_hdr())
    assert listing.status_code == 200
    entry = next(x for x in listing.json()["data"]
                 if x["subject_type"] == "ROLE" and x["subject_id"] == seed["role_id"])
    assert entry["knowledge_set_count"] == 1 and entry["subject_name"]


def test_role_subject_and_revoke_single(client, sessionmaker_):
    seed = _seed(sessionmaker_)
    api = client

    put = api.put(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr(),
        json={"knowledge_set_ids": [seed["ks_id"]]})
    assert put.status_code == 200, put.text
    assert put.json()["data"]["authorization"]["subject_name"].startswith("TESTSA 角色")

    detail = api.get(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr())
    assert detail.status_code == 200
    assert len(detail.json()["data"]["knowledge_sets"]) == 1

    from backend.core.modules.authorization.service import AuthorizationService
    from backend.shared.persistence.base import current_session

    @transactional()
    def _grant_id() -> int:
        items = AuthorizationService.list_grants(
            current_session(), subject_type="ROLE", subject_id=seed["role_id"],
            status="ACTIVE")["items"]
        return int(items[0]["grant_id"])

    gid = _grant_id()
    revoked = api.delete(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}/grants/{gid}",
        headers=_hdr())
    assert revoked.status_code == 200 and revoked.json()["data"]["status"] == "REVOKED"
    after = api.get(
        f"/api/v1/service-authorizations/ROLE/{seed['role_id']}", headers=_hdr())
    assert after.json()["data"]["knowledge_sets"] == []


def test_validation_errors(client, sessionmaker_):
    seed = _seed(sessionmaker_)
    api = client
    url = f"/api/v1/service-authorizations/ROLE/{seed['role_id']}"

    denied = api.put(f"/api/v1/service-authorizations/USER/{seed['user_id']}", headers=_hdr(), json={})
    assert denied.status_code == 422
    unknown_ks = api.put(url, headers=_hdr(), json={"knowledge_set_ids": [99999999]})
    assert unknown_ks.status_code == 404
    # 空请求体 = 三个维度与功能权限都不改，只读一次
    noop = api.put(url, headers=_hdr(), json={})
    assert noop.status_code == 200 and noop.json()["data"]["changed"] is False

    bad_subject = api.get("/api/v1/service-authorizations/APP/1", headers=_hdr())
    assert bad_subject.status_code == 422 and bad_subject.json()["code"] == "COMMON-0422"

    # ASSET 不能写入知识库 DATA 维度
    from backend.core.modules.authorization.service import AuthorizationService
    from backend.shared.persistence.base import current_session

    @transactional()
    def _apply_asset():
        return AuthorizationService.apply_grants(
            current_session(), "ROLE", seed["role_id"],
            [{"grant_dim": "DATA", "resource_type": "ASSET", "resource_id": 1}],
            operator=OPERATOR)

    with pytest.raises(ApiError) as unsupported:
        _apply_asset()
    assert unsupported.value.code == "COMMON-0422"
    assert unsupported.value.details["reason"] == "unsupported_dimension"


def test_requires_authentication(client):
    assert client.get("/api/v1/service-authorizations").status_code == 401
