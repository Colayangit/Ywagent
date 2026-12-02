"""鉴权、权限、租户依赖（M0-ID-03/04 实装；01 §3.1/3.2）。

- Bearer JWT（pyjwt HS256）→ claims{user_id, perm_version, exp, jti}。
- resolver 由 core authorization 在组合根注入（shared 不感知 core，分层契约）。
- perm_version deny-only 缓存（perm_cache）：缓存只存权威查询成功结果；
  权威查询失败 → 一律拒绝（AUTH-1403），禁止旧快照放行。
- 无权限 → AUTH-1403；令牌无效/过期 → AUTH-1002；会话吊销由 resolver 权威校验（AUTH-1003）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import jwt
from fastapi import Request

from backend.shared.common.errors import ApiError
from backend.shared.security import perm_cache


@dataclass
class AuthContext:
    """请求身份与权限上下文（agent 侧 run_token 解析结果同构）。"""

    user_id: int = 0
    username: str = ""
    perm_version: int = 0
    permission_codes: frozenset[str] = field(default_factory=frozenset)
    roles: tuple[str, ...] = ()
    session_jti: str = ""


@dataclass
class Principal(AuthContext):
    """向后兼容别名（骨架期端点引用）。"""


# ---- resolver 注入点（组合根 backend/bootstrap 绑定 core 实现） ----------------
_resolver: Callable[[dict[str, Any]], perm_cache.PermSnapshot] | None = None
_denied_auditor: Callable[[AuthContext | None, str, str], None] | None = None


def set_authorization_resolver(fn: Callable[[dict[str, Any]], perm_cache.PermSnapshot] | None) -> None:
    """注入权威权限解析器（core AuthorizationService；仅组合根/测试调用）。"""
    global _resolver
    _resolver = fn


def set_denied_auditor(fn: Callable[[AuthContext | None, str, str], None] | None) -> None:
    """注入越权拒绝审计器（core AuditRecorder.record_standalone；shared 不感知 core）。"""
    global _denied_auditor
    _denied_auditor = fn


def decode_token(token: str, secret: str | None = None, algorithm: str | None = None) -> dict[str, Any]:
    """解码并校验访问令牌（签名+过期）；无效/过期 → AUTH-1002。"""
    from backend.settings import get_settings

    cfg = get_settings()
    try:
        return jwt.decode(
            token,
            secret or cfg.jwt_secret,
            algorithms=[algorithm or cfg.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise ApiError("AUTH-1002", details={"reason": type(exc).__name__}) from exc


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        raise ApiError("COMMON-0401", details={"reason": "missing_bearer_token"})
    return auth[len("Bearer "):].strip()


def resolve_from_claims(claims: dict[str, Any], use_cache: bool = True) -> AuthContext:
    """claims → AuthContext（perm_version deny-only 缓存；权威失败只能拒绝）。

    - 缓存命中且 perm_version 与令牌一致 → 直接用缓存快照（快照必为权威成功结果）。
    - 否则走权威 resolver；resolver 抛错（DB 不可达等）→ AUTH-1403 拒绝，绝不放行。
    """
    user_id = int(claims["user_id"])
    token_perm_version = int(claims.get("perm_version", 0))

    if use_cache:
        cached = perm_cache.get(user_id)
        if cached is not None and cached.perm_version == token_perm_version:
            return AuthContext(
                user_id=user_id,
                username=str(claims.get("username", "")),
                perm_version=cached.perm_version,
                permission_codes=cached.permission_codes,
                roles=cached.roles,
                session_jti=str(claims.get("jti", "")),
            )

    if _resolver is None:
        # 组合根未绑定解析器：无法权威判定 → 只能拒绝
        raise ApiError("AUTH-1403", details={"reason": "authorization_resolver_unbound"})

    try:
        snap = _resolver(claims)  # resolver 内含会话吊销权威校验（吊销 → AUTH-1003）
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001 —— deny-only：权威查询失败一律拒绝
        raise ApiError("AUTH-1403", details={"reason": f"authoritative_lookup_failed: {type(exc).__name__}"}) from exc

    perm_cache.put(snap)
    return AuthContext(
        user_id=user_id,
        username=str(claims.get("username", "")),
        perm_version=snap.perm_version,
        permission_codes=snap.permission_codes,
        roles=snap.roles,
        session_jti=str(claims.get("jti", "")),
    )


def current_user(request: Request) -> AuthContext:
    """身份依赖：解析 Bearer（不做权限判断）。"""
    token = _extract_bearer(request)
    claims = decode_token(token)
    return resolve_from_claims(claims)


def _audit_denied(ctx: AuthContext | None, code: str, path: str) -> None:
    """越权拒绝审计（03 §19 拒绝类：独立事务提交，失败不影响拒绝响应）。

    审计器由组合根注入（core AuditRecorder.record_standalone）；
    未注入或审计失败均不影响拒绝结果本身。
    """
    if _denied_auditor is None:
        return
    try:
        _denied_auditor(ctx, code, path)
    except Exception:  # noqa: BLE001 —— 审计失败不阻断拒绝
        pass


def require_permission(code: str):
    """权限依赖工厂：require_permission("incident:read")（03 §20）。"""

    def _dep(request: Request) -> AuthContext:
        token = _extract_bearer(request)
        claims = decode_token(token)
        ctx = resolve_from_claims(claims)
        if code not in ctx.permission_codes:
            _audit_denied(ctx, code, request.url.path)
            raise ApiError("AUTH-1403", details={"required": code})
        return ctx

    return _dep


def require_perm(perm: str):
    """骨架期直通别名（既有骨架端点兼容；TODO M1：业务端点统一切换 require_permission）。

    与 M0-ID-04 的 require_permission 区分：require_permission 为强制鉴权实现。
    """

    def _dep(request: Request = None) -> Principal:  # noqa: ARG001
        return Principal()

    return _dep
