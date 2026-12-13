"""保护 ADMIN，补全资源范围，保留被撤销的历史记录。"""

from alembic import op
from sqlalchemy import text

revision = "m4_0028_admin_scope"
down_revision = "m4_0027_role_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(text("SET LOCAL lock_timeout = '5s'"))
    conn.execute(text("""
        LOCK TABLE public.sys_user, public.sys_role, public.sys_user_role,
                   public.resource_grant IN SHARE ROW EXCLUSIVE MODE
    """))
    conn.execute(text("""
        UPDATE public.resource_grant g SET status='REVOKED', updated_by=:actor,
               updated_at=CURRENT_TIMESTAMP
        WHERE g.status='ACTIVE' AND g.subject_type='ROLE' AND (
          NOT EXISTS (SELECT 1 FROM public.sys_role r WHERE r.role_id=g.subject_id)
          OR (EXISTS (SELECT 1 FROM public.sys_role r WHERE r.role_id=g.subject_id
                      AND left(r.code,9)='MIGRATED_')
              AND NOT EXISTS (SELECT 1 FROM public.sys_user_role ur WHERE ur.role_id=g.subject_id))
          OR (g.resource_id IS NOT NULL AND (
            (g.resource_type='KNOWLEDGE_SET' AND NOT EXISTS
             (SELECT 1 FROM public.knowledge_set k WHERE k.ks_id=g.resource_id))
            OR (g.resource_type='DATASOURCE' AND NOT EXISTS
             (SELECT 1 FROM public.datasource d WHERE d.datasource_id=g.resource_id))
            OR (g.resource_type='TOOL_SET' AND NOT EXISTS
             (SELECT 1 FROM public.tool_set t WHERE t.tool_set_id=g.resource_id))
            OR (g.resource_type='ASSISTANT' AND NOT EXISTS
             (SELECT 1 FROM public.assistant_config a WHERE a.config_id=g.resource_id)))))
    """), {"actor": revision})
    # 不自动启用已被停用的管理员，也不把普通角色改成管理员。
    admin = conn.execute(text("SELECT role_id, status FROM public.sys_role WHERE code='ADMIN'")).first()
    if admin and admin.status != "ACTIVE":
        raise RuntimeError("ADMIN 已被停用，请先核实管理员状态再升级")
    if admin:
        for dim, kind in (("DATA", "KNOWLEDGE_SET"), ("TOOL", "TOOL_SET"),
                          ("ASSISTANT", "ASSISTANT"), ("DATASOURCE", "DATASOURCE"),
                          ("ASSET", "ASSET")):
            params = {"role": admin.role_id, "dim": dim, "kind": kind, "actor": revision}
            # 已存在的无限期通配保留。旧明细标为撤销，避免重复计数。
            conn.execute(text("""
                UPDATE public.resource_grant SET status='REVOKED', updated_at=CURRENT_TIMESTAMP,
                    updated_by=:actor WHERE subject_type='ROLE' AND subject_id=:role
                    AND resource_type=:kind AND status='ACTIVE' AND
                    (resource_id IS NOT NULL OR grant_dim<>:dim OR valid_from IS NOT NULL OR valid_to IS NOT NULL)
            """), params)
            conn.execute(text("""
                INSERT INTO public.resource_grant
                  (subject_type,subject_id,grant_dim,resource_type,status,
                   created_by,updated_by,created_at,updated_at)
                SELECT 'ROLE',:role,:dim,:kind,'ACTIVE',:actor,:actor,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
                WHERE NOT EXISTS (SELECT 1 FROM public.resource_grant WHERE subject_type='ROLE'
                  AND subject_id=:role AND resource_type=:kind AND grant_dim=:dim
                  AND status='ACTIVE' AND resource_id IS NULL)
            """), params)
    conn.execute(text("""
        UPDATE public.sys_role SET revision=revision+1, updated_by=:actor, updated_at=CURRENT_TIMESTAMP,
          is_builtin=CASE WHEN code='ADMIN' THEN true ELSE is_builtin END
        WHERE code='ADMIN' OR role_id IN (SELECT subject_id FROM public.resource_grant
          WHERE subject_type='ROLE' AND updated_by=:actor)
    """), {"actor": revision})
    conn.execute(text("""
        UPDATE public.sys_user SET perm_version=perm_version+1 WHERE sys_user_id IN
          (SELECT ur.user_id FROM public.sys_user_role ur JOIN public.sys_role r
           ON r.role_id=ur.role_id WHERE r.updated_by=:actor)
    """), {"actor": revision})
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_episode_scope_asset ON public.alert_episode(asset_id)"))


def downgrade() -> None:
    raise RuntimeError("涉及角色范围变更，请停写并使用升级前备份与对应版本代码恢复。")
