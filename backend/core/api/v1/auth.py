"""认证端点（M0-ID-03，07 §2.0）：POST /auth/login、POST /auth/logout、GET /auth/me。

Router 只做参数校验与 Service 调用（AGENTS.md 原则 6），业务逻辑在 identity/authorization Service。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.identity.service import IdentityService
from backend.shared.common.errors import ApiError
from backend.shared.security.deps import AuthContext, current_user

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class LogoutIn(BaseModel):
    # 可选：不传则按 Authorization Bearer 撤销当前会话
    token: str | None = None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "-"


@router.post("/login")
def login(body: LoginIn, request: Request) -> dict:
    """登录：Argon2id 验证 + 连败锁定 + JWT 签发（identity.Service）。"""
    return IdentityService().authenticate(
        body.username, body.password, ip=_client_ip(request),
        user_agent=request.headers.get("User-Agent", "-"),
    )


@router.post("/logout")
def logout(body: LogoutIn, request: Request) -> dict:
    """登出：撤销会话（sys_session 写 revoked_at，即时生效）。"""
    token = body.token
    if not token:
        auth = request.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            raise ApiError("COMMON-0401", details={"reason": "missing_bearer_token"})
        token = auth[len("Bearer "):].strip()
    IdentityService().logout(token)
    return {"status": "ok"}


@router.get("/me")
def me(user: AuthContext = Depends(current_user)) -> dict:
    """当前用户：身份 + 权限快照（identity 用户视图 + authorization 权威解析）。"""
    view = IdentityService().user_view(user.user_id)
    perms = AuthorizationService().resolve_permissions(user.user_id)
    return {**view, "permission_codes": perms["permission_codes"], "roles": perms["roles"]}
