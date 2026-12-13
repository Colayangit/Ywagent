"""将个人资源范围转为独立角色，保留授权有效期及历史。"""

from alembic import op
from sqlalchemy import text

from backend.shared.common.ids import new_public_id

revision = "m4_0026_role_resources"
down_revision = "m4_0025_knowledge_category"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    subjects = connection.execute(text("""
        SELECT DISTINCT g.subject_id, u.username
        FROM public.resource_grant g JOIN public.sys_user u ON u.sys_user_id = g.subject_id
        WHERE g.subject_type = 'USER' AND g.status = 'ACTIVE'
          AND g.resource_type IN ('KNOWLEDGE_SET', 'TOOL_SET', 'ASSISTANT')
    """)).all()
    for user_id, username in subjects:
        public_id = new_public_id()
        role_id = connection.execute(text("""
            INSERT INTO public.sys_role
                (public_id, code, name, description, is_builtin, status, revision,
                 created_at, created_by, updated_at, updated_by)
            VALUES (:public_id, :code, :name, :description, false, 'ACTIVE', 1,
                    CURRENT_TIMESTAMP, :actor, CURRENT_TIMESTAMP, :actor)
            RETURNING role_id
        """), {"public_id": public_id, "code": f"MIGRATED_{public_id}",
               "name": f"历史资源 · {username}", "description": f"原用户 ID {user_id} 的资源范围，无功能权限",
               "actor": revision}).scalar_one()
        connection.execute(text("""
            INSERT INTO public.sys_user_role (user_id, role_id) VALUES (:uid, :rid)
        """), {"uid": user_id, "rid": role_id})
        connection.execute(text("""
            UPDATE public.resource_grant SET subject_type = 'ROLE', subject_id = :rid,
                   updated_at = CURRENT_TIMESTAMP, updated_by = :actor
            WHERE subject_type = 'USER' AND subject_id = :uid AND status = 'ACTIVE'
              AND resource_type IN ('KNOWLEDGE_SET', 'TOOL_SET', 'ASSISTANT')
        """), {"uid": user_id, "rid": role_id, "actor": revision})
    connection.execute(text("""
        UPDATE public.sys_user SET perm_version = perm_version + 1
        WHERE sys_user_id IN (SELECT user_id FROM public.sys_user_role)
    """))


def downgrade() -> None:
    raise RuntimeError("角色可能已重新分配，回退须恢复迁移前备份，避免将共享授权错误转回个人。")
