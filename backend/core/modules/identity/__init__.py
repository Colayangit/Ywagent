"""business/identity：用户·组织·角色·菜单·认证（Argon2id、perm_version）——03 §1。

M0-ID-02/03/05：迁移 m0_0003、认证端点、凭据密文已落地（service.py/models.py）。
"""

from backend.core.modules.identity.service import IdentityService

__all__ = ["IdentityService"]
