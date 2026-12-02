"""M0-ID-02/03/04/05、M0-AU-01、M0-SH-05/06 集成测试（金仓实库）。

覆盖：迁移循环（见 test_migrations.py 全库 base↔head）、登录成功/失败/锁定、
失败审计独立事务、令牌与 me、perm_version 递增、require_permission 403、
deny-only、凭据密文无明文。测试数据前缀 TESTID（conftest 统一清理）。
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.identity.service import (
    EVT_LOGIN_FAILED,
    IdentityService,
    hash_password,
)
from backend.shared.common.errors import ApiError
from backend.shared.persistence import transactional
from backend.shared.persistence.base import current_session
from backend.shared.security import perm_cache
from backend.shared.security.deps import (
    decode_token,
    require_permission,
    set_authorization_resolver,
)
from backend.bootstrap.composition import bind_security

UID = "pytest-m0id"

from fastapi import Request  # noqa: E402
from fastapi.responses import ORJSONResponse  # noqa: E402
from backend.shared.common.errors import envelope  # noqa: E402


def _client(app: FastAPI) -> TestClient:
    """统一错误信封处理器（与 backend/app.py 同口径）。"""

    async def _handler(request: Request, exc: ApiError) -> ORJSONResponse:
        return ORJSONResponse(status_code=exc.status_code, content=exc.envelope())

    app.add_exception_handler(ApiError, _handler)
    return TestClient(app)


def _uname() -> str:
    return f"TESTID_user_{uuid.uuid4().hex[:10]}"


@pytest.fixture(autouse=True)
def _bind_security_and_cache():
    bind_security()
    perm_cache.clear()
    yield
    perm_cache.clear()
    set_authorization_resolver(None)


def _mk_user(sessionmaker_, username: str, password: str = "Correct-Str0ng-Pw!"):
    from backend.core.modules.identity.service import hash_password
    from backend.core.modules.identity.models import SysUser

    with sessionmaker_() as s:
        with s.begin():
            user = SysUser(
                username=username,
                password_hash=hash_password(password),
                display_name="测试用户",
                created_by=UID,
            )
            s.add(user)
            s.flush()
            return int(user.sys_user_id)


# ---------------------------------------------------------------------------
# 登录：成功 / 失败 / 锁定
# ---------------------------------------------------------------------------

def test_login_success_and_token_me(sessionmaker_) -> None:
    username = _uname()
    _mk_user(sessionmaker_, username)
    svc = IdentityService()
    result = svc.authenticate(username, "Correct-Str0ng-Pw!", ip="127.0.0.1")
    assert result["access_token"]
    claims = decode_token(result["access_token"])
    assert claims["user_id"] == result["user_id"]
    assert claims["perm_version"] >= 1
    assert claims["jti"]

    # /auth/me 全链路（身份 + 权限解析）
    app = FastAPI()
    from backend.core.api.v1.auth import router as auth_router

    app.include_router(auth_router, prefix="/api/v1")
    client = _client(app)
    resp = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {result['access_token']}"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == username
    assert "permission_codes" in body and body["perm_version"] == claims["perm_version"]


def test_login_bad_credentials(sessionmaker_) -> None:
    username = _uname()
    _mk_user(sessionmaker_, username)
    with pytest.raises(ApiError) as ei:
        IdentityService().authenticate(username, "wrong-password")
    assert ei.value.code == "AUTH-1001"


def test_login_lockout_after_5_failures(sessionmaker_) -> None:
    username = _uname()
    _mk_user(sessionmaker_, username)
    svc = IdentityService()
    codes = []
    for _ in range(5):
        try:
            svc.authenticate(username, "wrong-password")
        except ApiError as e:
            codes.append(e.code)
    assert codes == ["AUTH-1001"] * 4 + ["AUTH-1004"]  # 第 5 次触发锁定
    # 锁定后正确密码也拒绝
    with pytest.raises(ApiError) as ei:
        svc.authenticate(username, "Correct-Str0ng-Pw!")
    assert ei.value.code == "AUTH-1004"


@transactional("REQUIRED")
def _login_and_force_rollback(username: str) -> None:
    """登录失败后强制外层回滚（验证失败审计 REQUIRES_NEW 不随业务回滚丢失）。"""
    try:
        IdentityService().authenticate(username, "wrong-password")
    except ApiError:
        pass
    raise RuntimeError("force-rollback")


def test_login_failure_audit_survives_rollback(sessionmaker_) -> None:
    from backend.core.modules.audit.models import AuditLog

    username = _uname()
    _mk_user(sessionmaker_, username)
    with pytest.raises(RuntimeError, match="force-rollback"):
        _login_and_force_rollback(username)
    # 外层回滚后，失败审计独立事务已提交
    with sessionmaker_() as s:
        rows = s.execute(
            select(AuditLog).where(
                AuditLog.event_code == EVT_LOGIN_FAILED, AuditLog.subject_id == username
            )
        ).scalars().all()
        assert len(rows) == 1
        assert rows[0].result == "DENIED"


# ---------------------------------------------------------------------------
# 登出与会话吊销
# ---------------------------------------------------------------------------

def test_logout_revokes_session(sessionmaker_) -> None:
    username = _uname()
    _mk_user(sessionmaker_, username)
    svc = IdentityService()
    result = svc.authenticate(username, "Correct-Str0ng-Pw!")
    svc.logout(result["access_token"])
    with pytest.raises(ApiError) as ei:
        svc.current_user(result["access_token"])
    assert ei.value.code == "AUTH-1003"


# ---------------------------------------------------------------------------
# 权限：perm_version 递增 / require_permission / deny-only
# ---------------------------------------------------------------------------

def _mk_role(sessionmaker_, codes: list[str]) -> int:
    from backend.core.modules.authorization.models import SysRole

    code = f"TESTID_role_{uuid.uuid4().hex[:10]}"
    with sessionmaker_() as s:
        with s.begin():
            role = SysRole(public_id=code, code=code, name="测试角色", created_by=UID)
            s.add(role)
            s.flush()
            role_id = int(role.role_id)
    AuthorizationService().set_role_permissions(role_id, codes, operator=UID)
    return role_id


def test_perm_version_propagation(sessionmaker_) -> None:
    authz = AuthorizationService()
    username = _uname()
    user_id = _mk_user(sessionmaker_, username)
    role_id = _mk_role(sessionmaker_, ["audit:read"])

    with sessionmaker_() as s:
        from backend.core.modules.authorization.models import SysUserRef

        pv0 = s.get(SysUserRef, user_id).perm_version

    authz.assign_role(user_id, role_id, operator=UID)
    with sessionmaker_() as s:
        from backend.core.modules.authorization.models import SysUserRef

        pv1 = s.get(SysUserRef, user_id).perm_version
    assert pv1 == pv0 + 1  # sys_user_role 变更 → +1

    # 角色权限码变更 → 角色全部成员 perm_version +1
    authz.set_role_permissions(role_id, ["audit:read", "identity:manage"], operator=UID)
    with sessionmaker_() as s:
        from backend.core.modules.authorization.models import SysUserRef

        pv2 = s.get(SysUserRef, user_id).perm_version
    assert pv2 == pv1 + 1

    perms = authz.resolve_permissions(user_id)
    assert set(perms["permission_codes"]) == {"audit:read", "identity:manage"}
    assert perms["perm_version"] == pv2


def test_require_permission_403_and_denied_audit(sessionmaker_) -> None:
    username = _uname()
    user_id = _mk_user(sessionmaker_, username)
    svc = IdentityService()
    result = svc.authenticate(username, "Correct-Str0ng-Pw!")

    app = FastAPI()

    @app.get("/secure")
    def secure(user=Depends(require_permission("audit:read"))):  # noqa: ANN202
        return {"ok": True, "user_id": user.user_id}

    client = _client(app)
    token = result["access_token"]

    # 角色未授权该权限码 → AUTH-1403
    resp = client.get("/secure", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "AUTH-1403"

    # 越权拒绝审计已独立提交
    from backend.core.modules.audit.models import AuditLog

    with sessionmaker_() as s:
        rows = s.execute(
            select(AuditLog).where(
                AuditLog.event_code == "authz_denied", AuditLog.subject_id == str(user_id)
            )
        ).scalars().all()
        assert len(rows) == 1

    # 授权后放行
    role_id = _mk_role(sessionmaker_, ["audit:read"])
    AuthorizationService().assign_role(user_id, role_id, operator=UID)
    resp = client.get("/secure", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_deny_only_on_authoritative_failure(sessionmaker_) -> None:
    username = _uname()
    _mk_user(sessionmaker_, username)
    result = IdentityService().authenticate(username, "Correct-Str0ng-Pw!")
    token = result["access_token"]

    app = FastAPI()

    @app.get("/secure")
    def secure(user=Depends(require_permission("audit:read"))):  # noqa: ANN202
        return {"ok": True}

    client = _client(app)

    # 权威查询失败（resolver 抛非 ApiError）→ 只能拒绝（403 AUTH-1403），绝不放行
    def _boom(claims):
        raise RuntimeError("db down")

    set_authorization_resolver(_boom)
    resp = client.get("/secure", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "AUTH-1403"


def test_session_revoked_checked_authoritatively(sessionmaker_) -> None:
    """resolver 权威校验会话吊销：即使缓存/令牌未过期，吊销后即拒。"""
    username = _uname()
    _mk_user(sessionmaker_, username)
    svc = IdentityService()
    result = svc.authenticate(username, "Correct-Str0ng-Pw!")
    jti = result["jti"]
    svc.revoke_session(jti, operator=UID)
    with pytest.raises(ApiError) as ei:
        AuthorizationService().resolve_snapshot(decode_token(result["access_token"]))
    assert ei.value.code == "AUTH-1003"


# ---------------------------------------------------------------------------
# 凭据密文（ID-05）
# ---------------------------------------------------------------------------

def test_credential_cipher_no_plaintext(sessionmaker_) -> None:
    svc = IdentityService()
    ref = f"TESTID_cred://{uuid.uuid4().hex[:10]}"
    secret = "S3cr3t-Plaintext-Payload"
    svc.put_credential(ref, secret, cred_type="DB_PASSWORD", owner_module="identity")

    # 库中无明文（cipher_text 为密文）
    with sessionmaker_() as s:
        row = s.execute(
            text("SELECT cipher_text, key_version FROM public.credential WHERE ref_key = :r"),
            {"r": ref},
        ).first()
        assert row is not None
        cipher = bytes(row[0])
        assert secret.encode() not in cipher
        assert row[1] == 1

    # 运行时解密还原
    assert svc.inject_credential(ref) == secret
