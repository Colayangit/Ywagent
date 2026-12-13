from importlib import import_module

import pytest
from sqlalchemy.schema import CreateTable
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.core.modules.assistant.models import ToolSet
from backend.core.modules.assistant.service import AssistantService, authorized_assistant
from backend.core.modules.authorization import service
from backend.core.modules.authorization.models import (
    AuthorizationBase, ResourceGrant, SysRole, SysUserRef, SysUserRole,
)
from backend.core.modules.knowledge.models import KnowledgeSet
from backend.shared.common.errors import ApiError
from backend.shared.persistence import base


@pytest.fixture
def database(monkeypatch):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
        for table in [*AuthorizationBase.metadata.sorted_tables, KnowledgeSet.__table__, ToolSet.__table__]:
            ddl = str(CreateTable(table).compile(engine)).replace("BIGINT", "INTEGER")
            connection.exec_driver_sql(ddl)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(base, "_default_sessionmaker", factory)
    monkeypatch.setattr(service, "record", lambda *args, **kwargs: None)
    with factory.begin() as session:
        session.add_all([
            SysUserRef(sys_user_id=1, username="first"),
            SysUserRef(sys_user_id=2, username="second"),
            SysRole(role_id=1, code="OPS", public_id="ops", name="运维"),
            SysRole(role_id=2, code="READ", public_id="read", name="只读"),
            KnowledgeSet(ks_id=10, name="手册", public_id="manual"),
            KnowledgeSet(ks_id=11, name="其他", public_id="other"),
            ToolSet(tool_set_id=7, public_id="tools", name="知识", tools_json=["knowledge.search"]),
        ])
    yield factory
    engine.dispose()


def test_admin_protected_even_without_builtin_flag(database):
    with database.begin() as session:
        session.get(SysRole, 1).code = "ADMIN"
    auth = service.AuthorizationService()
    with pytest.raises(ApiError):
        auth.update_role(1, status="DISABLED")
    with pytest.raises(ApiError):
        auth.delete_role(1)


def test_all_scopes_roundtrip(database, monkeypatch):
    from backend.core.api.v1 import service_authorization as api
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kw: [])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [])
    actor = AuthContext(user_id=2, username="operator")
    auth = service.AuthorizationService()
    auth.assign_role(1, 1)
    body = api.SubjectGrantsIn(knowledge_set_ids="*", assistant_ids="*", tool_set_ids="*",
                               asset_ids="*", datasource_ids="*")
    expected = sorted(kind for _, kind in service.SERVICE_GRANT_TYPES)
    result = api.put_service_authorization("ROLE", 1, body, actor)["data"]
    assert result["authorization"]["wildcard_types"] == expected
    assert not api.put_service_authorization("ROLE", 1, body, actor)["data"]["changed"]
    api.put_service_authorization("ROLE", 1, api.SubjectGrantsIn(codes=["agent:chat"]), actor)
    with database.begin() as session:
        session.add(KnowledgeSet(ks_id=12345, public_id="new", name="新库"))
        session.flush()
        assert auth.granted_resource_ids(session, 1, "KNOWLEDGE_SET", [12345]) == [12345]
        for kind in expected:
            assert auth.explicit_resource_scope(session, 1, kind) is None
            assert auth.explicit_resource_scope(session, 2, kind) == []
    api.put_service_authorization("ROLE", 1, api.SubjectGrantsIn(knowledge_set_ids=[]), actor)
    with database() as session:
        assert auth.explicit_resource_scope(session, 1, "KNOWLEDGE_SET") == []
        assert auth.explicit_resource_scope(session, 1, "TOOL_SET") is None


def test_grant_cleanup_and_disabled_summary(database):
    auth = service.AuthorizationService()
    auth.grant("ROLE", 1, "DATA", "KNOWLEDGE_SET", 10)
    auth.grant("ROLE", 2, "DATA", "KNOWLEDGE_SET", None)
    auth.update_role(2, status="DISABLED")
    with database.begin() as session:
        assert [g["subject_id"] for g in auth.list_grant_subjects(session)] == [1]
        assert auth.purge_resource_grants(session, "KNOWLEDGE_SET", 10) == 1
        assert not auth.list_grant_subjects(session)
        assert session.query(ResourceGrant).filter_by(subject_id=1).one().status == "REVOKED"
        assert session.query(ResourceGrant).filter_by(subject_id=2).one().status == "ACTIVE"


def test_loopback_exception_only_for_table():
    from backend.shared.security.egress import EgressDenied, EgressGuard

    guard = EgressGuard(private_allow={"DATASOURCE": ["127.0.0.1/32", "::1/128"]})
    guard.check_host("127.0.0.1", 54321, purpose="DATASOURCE")
    for url in ("http://127.0.0.1", "https://[::1]"):
        with pytest.raises(EgressDenied):
            guard.check_url(url, purpose="DATASOURCE")


def test_scope_and_revocation(database):
    auth = service.AuthorizationService()
    auth.set_role_permissions(1, ["agent:chat"])
    auth.grant("ROLE", 1, "DATA", "KNOWLEDGE_SET", 10)
    auth.grant("ROLE", 2, "DATA", "KNOWLEDGE_SET", 11)

    def visible():
        with database() as session:
            return auth.granted_resource_ids(session, 1, "KNOWLEDGE_SET", [10, 11])

    assert not visible()
    assert not auth.resolve_permissions(1)["permission_codes"]
    auth.set_user_roles(1, [1, 2])
    assert visible() == [10, 11]
    version = auth.resolve_permissions(1)["perm_version"]
    auth.update_role(1, status="DISABLED")
    assert auth.resolve_permissions(1)["perm_version"] > version
    assert not auth.resolve_permissions(1)["permission_codes"]
    assert visible() == [11]
    auth.set_user_roles(1, [])
    assert not visible()
    with pytest.raises(ApiError):
        auth.grant("USER", 1, "DATA", "KNOWLEDGE_SET", 10)


def test_assistant_and_tools(database, monkeypatch):
    auth = service.AuthorizationService()
    auth.set_user_roles(1, [1])
    monkeypatch.setattr(AssistantService, "active_snapshot", lambda self: {
        "config_id": 5, "tool_set_id": 7, "tool_set": {"tools": ["knowledge.search"]},
        "knowledge_set_ids": [10, 11], "tool_enabled": {"knowledge.search": True},
    })
    with pytest.raises(ApiError) as denied:
        authorized_assistant(1)
    assert denied.value.code == "AUTH-1403"
    auth.grant("ROLE", 1, "ASSISTANT", "ASSISTANT", 5)
    auth.grant("ROLE", 1, "DATA", "KNOWLEDGE_SET", 10)
    with pytest.raises(ApiError):
        authorized_assistant(1, "knowledge.search")
    grant = auth.grant("ROLE", 1, "TOOL", "TOOL_SET", 7)
    assert authorized_assistant(1, "knowledge.search")["knowledge_set_ids"] == [10]
    with pytest.raises(ApiError):
        authorized_assistant(1, "datasource.query")
    auth.revoke_grant(grant)
    with pytest.raises(ApiError):
        authorized_assistant(1, "knowledge.search")


def test_role_data_scopes(database, monkeypatch):
    from backend.core.api.v1 import service_authorization as api
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kwargs: [])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [])
    monkeypatch.setattr(api, "_sources", lambda s: [{"datasource_id": 3, "status": "ACTIVE"}])
    big = "9007199254740993"
    monkeypatch.setattr(api, "_assets", lambda s, ids: {"assets": [{"asset_id": big}]})
    auth = service.AuthorizationService()
    actor = AuthContext(user_id=2, username="operator")

    def save(**kwargs):
        return api.put_service_authorization("ROLE", 1, api.SubjectGrantsIn(**kwargs), actor)["data"]

    def visible(kind):
        with database() as session:
            return auth.explicit_resource_scope(session, 1, kind)

    with database.begin() as session:
        session.add(ResourceGrant(subject_type="USER", subject_id=1, grant_dim="DATA",
                                  resource_type="DATASOURCE", resource_id=None))
    assert visible("DATASOURCE") == []
    result = save(asset_ids=[big], datasource_ids=[3])
    assert result["authorization"]["asset_ids"] == [big]
    assert visible("ASSET") == []
    auth.set_user_roles(1, [1, 2])
    assert visible("ASSET") == [int(big)]
    assert visible("DATASOURCE") == [3]
    with pytest.raises(ApiError):
        save(datasource_ids=[99], asset_ids=[])
    assert visible("ASSET") == [int(big)]
    save(asset_ids="*")
    assert visible("ASSET") is None
    assert visible("DATASOURCE") == [3]
    save(datasource_ids=[])
    assert visible("DATASOURCE") == []
    assert visible("ASSET") is None
    with database.begin() as session:
        session.get(SysRole, 1).status = "DISABLED"
    assert visible("ASSET") == []
    with pytest.raises(ApiError):
        auth.assign_role(2, 1)


@pytest.mark.parametrize("bulk", [True, False])
def test_detach_exclusive_role(database, bulk):
    auth = service.AuthorizationService()
    with database.begin() as session:
        session.get(SysRole, 1).code = "MIGRATED_test"
        session.add(SysUserRole(user_id=1, role_id=1))
    auth.grant("ROLE", 1, "ASSET", "ASSET", 10)
    with pytest.raises(ApiError):
        auth.set_user_roles(2, [1])
    if bulk:
        auth.set_user_roles(1, [])
    else:
        auth.remove_role(1, 1)
    with database() as session:
        assert session.get(SysRole, 1) is None
        assert not session.query(ResourceGrant).count()


def test_mixed_incident_scope(database, monkeypatch):
    from backend.core.modules.incident.contracts import IncidentContractAdapter as adapter

    monkeypatch.setattr(adapter, "_asset_scope", staticmethod(lambda *_: [10]))
    with database() as session:
        for ids in ([], [11], [10, 11]):
            monkeypatch.setattr(adapter, "_incident_asset_ids", staticmethod(lambda *_: ids))
            with pytest.raises(ApiError):
                adapter._assert_in_scope(session, 1, 11)


def test_legacy_scope_is_private(database, monkeypatch):
    migration = import_module("backend.core.migrations.versions.m4_0026_role_resources")
    with database.begin() as session:
        session.add_all([SysUserRole(user_id=uid, role_id=1) for uid in [1, 2]])
        session.add(ResourceGrant(subject_type="USER", subject_id=1, grant_dim="DATA",
                                  resource_type="KNOWLEDGE_SET", resource_id=10))
    with database.kw["bind"].begin() as connection:
        monkeypatch.setattr(migration.op, "get_bind", lambda: connection)
        migration.upgrade()
        migration.upgrade()
        assert connection.scalar(text("SELECT COUNT(*) FROM public.sys_role")) == 3
    with database() as session:
        granted = service.AuthorizationService.granted_resource_ids
        assert granted(session, 1, "KNOWLEDGE_SET", [10]) == [10]
        assert not granted(session, 2, "KNOWLEDGE_SET", [10])


def test_atomic_save_and_conflict(database, monkeypatch):
    from backend.core.api.v1.service_authorization import SubjectGrantsIn, put_service_authorization
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kwargs: [
        {"ks_id": 10, "name": "手册", "status": "ACTIVE"}])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [])
    actor = AuthContext(user_id=2, username="operator")
    body = SubjectGrantsIn(codes=["agent:chat"], knowledge_set_ids=[10], expected_revision=1)
    result = put_service_authorization("ROLE", 1, body, actor)
    assert result["data"]["authorization"]["knowledge_sets"][0]["ks_id"] == 10
    auth = service.AuthorizationService()
    assert auth.role_permissions(1) == ["agent:chat"]
    with pytest.raises(ApiError) as conflict:
        put_service_authorization("ROLE", 1, SubjectGrantsIn(codes=[], expected_revision=1), actor)
    assert conflict.value.code == "COMMON-1409"
    with pytest.raises(ApiError):
        put_service_authorization("ROLE", 1, SubjectGrantsIn(codes=[], knowledge_set_ids=[111]), actor)
    assert auth.role_permissions(1) == ["agent:chat"]
    with pytest.raises(ApiError):
        put_service_authorization("USER", 1, body, actor)


def test_last_admin_and_disabled_knowledge(database):
    auth = service.AuthorizationService()
    with database.begin() as session:
        session.get(SysRole, 1).code = "ADMIN"
        session.get(KnowledgeSet, 10).status = "DISABLED"
    auth.set_user_roles(1, [1])
    with pytest.raises(ApiError):
        auth.set_user_roles(1, [])
    with pytest.raises(ApiError):
        auth.set_role_permissions(1, [])
    auth.grant("ROLE", 1, "DATA", "KNOWLEDGE_SET", 10)
    with database() as session:
        assert not auth.granted_resource_ids(session, 1, "KNOWLEDGE_SET", [10])


def test_write_failure_rolls_back_both_dimensions(database, monkeypatch):
    from backend.core.api.v1.service_authorization import SubjectGrantsIn, put_service_authorization
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kwargs: [
        {"ks_id": 10, "name": "手册", "status": "ACTIVE"}])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [])

    def fail_on_resource_audit(session, **kwargs):
        if kwargs["event_code"] == service.EVT_SERVICE_GRANT_CHANGED:
            raise RuntimeError("audit unavailable")

    monkeypatch.setattr(service, "record", fail_on_resource_audit)
    body = SubjectGrantsIn(codes=["agent:chat"], knowledge_set_ids=[10], expected_revision=1)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        put_service_authorization("ROLE", 1, body, AuthContext(user_id=2, username="operator"))
    assert service.AuthorizationService().role_permissions(1) == []
    with database() as session:
        assert session.get(SysRole, 1).revision == 1
        assert session.query(ResourceGrant).count() == 0


def test_partial_save_keeps_untouched_dimensions(database, monkeypatch):
    from backend.core.api.v1.service_authorization import SubjectGrantsIn, put_service_authorization
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kwargs: [
        {"ks_id": 10, "name": "手册", "status": "ACTIVE"}])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [
        {"config_id": 5, "name": "助手", "status": "PUBLISHED"}])
    actor = AuthContext(user_id=2, username="operator")
    auth = service.AuthorizationService()
    auth.set_user_roles(1, [1])

    put_service_authorization("ROLE", 1, SubjectGrantsIn(
        knowledge_set_ids=[10], assistant_ids=[5], expected_revision=1), actor)
    # 只改功能权限：两个资源维度保持原样
    put_service_authorization("ROLE", 1, SubjectGrantsIn(
        codes=["agent:chat"], expected_revision=2), actor)
    with database() as session:
        assert auth.granted_resource_ids(session, 1, "KNOWLEDGE_SET", [10]) == [10]
        assert auth.granted_resource_ids(session, 1, "ASSISTANT", [5]) == [5]
    assert auth.role_permissions(1) == ["agent:chat"]
    # 显式传空数组才清空该维度，另一维度仍保留
    put_service_authorization("ROLE", 1, SubjectGrantsIn(
        knowledge_set_ids=[], expected_revision=3), actor)
    with database() as session:
        assert auth.granted_resource_ids(session, 1, "KNOWLEDGE_SET", [10]) == []
        assert auth.granted_resource_ids(session, 1, "ASSISTANT", [5]) == [5]


def test_untouched_dimension_keeps_wildcard(database, monkeypatch):
    from backend.core.api.v1.service_authorization import SubjectGrantsIn, put_service_authorization
    from backend.core.modules.knowledge.service import KnowledgeService
    from backend.shared.security.deps import AuthContext

    monkeypatch.setattr(KnowledgeService, "list_knowledge_sets", lambda *args, **kwargs: [
        {"ks_id": 10, "name": "手册", "status": "ACTIVE"}])
    monkeypatch.setattr(AssistantService, "list_configs", lambda self: [])
    auth = service.AuthorizationService()
    auth.grant("ROLE", 1, "TOOL", "TOOL_SET", None)  # 历史通配行
    put_service_authorization("ROLE", 1, SubjectGrantsIn(
        knowledge_set_ids=[10], expected_revision=2),
        AuthContext(user_id=2, username="operator"))
    with database() as session:
        rows = session.query(ResourceGrant).filter_by(
            subject_type="ROLE", grant_dim="TOOL", status="ACTIVE").all()
        assert [row.resource_id for row in rows] == [None]


def test_purge_user_bindings_removes_exclusive_migrated_role(database):
    auth = service.AuthorizationService()
    with database.begin() as session:
        session.add(SysRole(role_id=9, code="MIGRATED_x", public_id="mig1",
                            name="历史资源 · first"))
        session.add(SysUserRole(user_id=1, role_id=9))
        session.add(SysUserRole(user_id=2, role_id=9))
        session.add(ResourceGrant(subject_type="ROLE", subject_id=9, grant_dim="DATA",
                                  resource_type="KNOWLEDGE_SET", resource_id=10))
    # 仍有一名成员：只解除绑定，角色与授权保留
    with database.begin() as session:
        auth.purge_user_bindings(session, 1)
    with database() as session:
        assert session.get(SysRole, 9) is not None
        assert session.query(SysUserRole).filter_by(role_id=9).count() == 1
        assert session.query(ResourceGrant).filter_by(subject_id=9).count() == 1
    # 最后一名成员被删：角色及其授权一并清理
    with database.begin() as session:
        auth.purge_user_bindings(session, 2)
    with database() as session:
        assert session.get(SysRole, 9) is None
        assert session.query(ResourceGrant).filter_by(subject_id=9).count() == 0


def test_unbound_tool_set_requires_explicit_switch(database, monkeypatch):
    auth = service.AuthorizationService()
    auth.set_user_roles(1, [1])
    auth.grant("ROLE", 1, "ASSISTANT", "ASSISTANT", 5)
    auth.grant("ROLE", 1, "TOOL", "TOOL_SET", 7)
    switches = {}
    monkeypatch.setattr(AssistantService, "active_snapshot", lambda self: {
        "config_id": 5, "tool_enabled": switches,
    })
    with pytest.raises(ApiError):
        authorized_assistant(1, "knowledge.search")
    switches["knowledge.search"] = True
    assert authorized_assistant(1, "knowledge.search")["tool_enabled"]["knowledge.search"]
    with database.begin() as session:
        session.get(ToolSet, 7).status = "DISABLED"
    with pytest.raises(ApiError):
        authorized_assistant(1, "knowledge.search")
