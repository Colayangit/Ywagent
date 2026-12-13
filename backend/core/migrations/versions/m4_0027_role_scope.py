"""撤销孤立授权，迁移工具数据范围，保留原有管理员访问。"""

from alembic import op
from sqlalchemy import text

from backend.shared.common.ids import new_public_id

revision = "m4_0027_role_scope"
down_revision = "m4_0026_role_resources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(text("""
        LOCK TABLE public.sys_user, public.sys_role, public.sys_user_role,
            public.resource_grant IN SHARE ROW EXCLUSIVE MODE NOWAIT
    """))
    conn.execute(text("""
        UPDATE public.resource_grant g SET status='REVOKED',
            updated_by=:actor, updated_at=CURRENT_TIMESTAMP
        WHERE g.status='ACTIVE' AND (
            (g.subject_type='USER' AND NOT EXISTS
              (SELECT 1 FROM public.sys_user u WHERE u.sys_user_id=g.subject_id))
            OR (g.subject_type='ROLE' AND NOT EXISTS
              (SELECT 1 FROM public.sys_role r WHERE r.role_id=g.subject_id)))
    """), {"actor": revision})
    # 历史专属角色已无成员，禁止再次分配，保留审计记录。
    conn.execute(text("""
        UPDATE public.sys_role r SET status='DISABLED', revision=revision+1,
            updated_by=:actor, updated_at=CURRENT_TIMESTAMP
        WHERE r.created_by='m4_0026_role_resources' AND NOT EXISTS
            (SELECT 1 FROM public.sys_user_role ur WHERE ur.role_id=r.role_id)
    """), {"actor": revision})
    # 已有限制的管理员不自动放宽。普通角色需要显式勾选。
    for kind in ("DATASOURCE", "ASSET"):
        conn.execute(text("""
            INSERT INTO public.resource_grant
                (subject_type, subject_id, grant_dim, resource_type, resource_id,
                 status, created_at, created_by, updated_at, updated_by)
            SELECT 'ROLE', r.role_id, :kind, :kind, NULL,
                   'ACTIVE', CURRENT_TIMESTAMP, :actor, CURRENT_TIMESTAMP, :actor
            FROM public.sys_role r WHERE r.code='ADMIN' AND r.status='ACTIVE'
            AND NOT EXISTS (
                SELECT 1 FROM public.resource_grant g
                WHERE g.status='ACTIVE' AND g.resource_type=:kind AND (
                    (g.subject_type='ROLE' AND g.subject_id=r.role_id) OR
                    (g.subject_type='USER' AND g.subject_id IN
                        (SELECT user_id FROM public.sys_user_role WHERE role_id=r.role_id))))
        """), {"kind": kind, "actor": revision})
    # 保留旧 USER 范围及有效期，绝不合并到共享角色。
    for uid in conn.execute(text("""
        SELECT DISTINCT subject_id FROM public.resource_grant WHERE subject_type='USER'
        AND resource_type IN ('DATASOURCE','ASSET') AND status='ACTIVE'
    """)).scalars().all():
        pid = new_public_id()
        rid = conn.execute(text("""
            INSERT INTO public.sys_role
                (public_id, code, name, is_builtin, status, revision,
                 created_at, created_by, updated_at, updated_by)
            VALUES (:pid, :code, :name, false, 'ACTIVE', 1,
                    CURRENT_TIMESTAMP, :actor, CURRENT_TIMESTAMP, :actor) RETURNING role_id
        """), {"pid": pid, "code": f"MIGRATED_{pid}", "name": f"历史数据范围 · {uid}",
               "actor": revision}).scalar_one()
        conn.execute(text("INSERT INTO public.sys_user_role (user_id, role_id) VALUES (:uid, :rid)"),
                     {"uid": uid, "rid": rid})
        conn.execute(text("""
            UPDATE public.resource_grant SET subject_type='ROLE', subject_id=:rid,
                grant_dim=resource_type, updated_by=:actor, updated_at=CURRENT_TIMESTAMP
            WHERE subject_type='USER' AND subject_id=:uid AND status='ACTIVE'
              AND resource_type IN ('DATASOURCE','ASSET')
        """), {"uid": uid, "rid": rid, "actor": revision})
    conn.execute(text("""
        UPDATE public.sys_role SET revision=revision+1 WHERE role_id IN (
            SELECT subject_id FROM public.resource_grant WHERE subject_type='ROLE'
            AND status='ACTIVE' AND updated_by=:actor)
    """), {"actor": revision})
    conn.execute(text("""
        UPDATE public.sys_user SET perm_version=perm_version+1
        WHERE sys_user_id IN (SELECT user_id FROM public.sys_user_role)
    """))


def downgrade() -> None:
    raise RuntimeError("请从迁移前备份恢复授权及对应代码，禁止自动恢复孤立授权。")
