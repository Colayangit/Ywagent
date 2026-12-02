"""business/authorization：授权模块（角色/权限码/resource_grant/perm_version 传播，deny-only 缓存）——03 §20。

M0-ID-04：AuthorizationService.resolve_permissions / grant / revoke_grant /
set_role_permissions 已落地（service.py/models.py）。
"""

from backend.core.modules.authorization.service import AuthorizationService

__all__ = ["AuthorizationService"]
