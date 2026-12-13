-- 只读。升级完成时 ADMIN 应启用且内置，第二个查询应返回 5 行，每行一个有效通配。
SELECT current_database(), v.version_num, r.role_id, r.status, r.is_builtin,
       (SELECT count(*) FROM public.sys_user_role ur JOIN public.sys_user u
        ON u.sys_user_id=ur.user_id WHERE ur.role_id=r.role_id AND u.status='ACTIVE') AS active_members
FROM public.alembic_version v CROSS JOIN public.sys_role r WHERE r.code='ADMIN';

SELECT g.grant_dim, g.resource_type, count(*) AS wildcard_rows
FROM public.resource_grant g JOIN public.sys_role r ON r.role_id=g.subject_id
WHERE r.code='ADMIN' AND g.subject_type='ROLE' AND g.status='ACTIVE'
  AND g.resource_id IS NULL AND g.valid_from IS NULL AND g.valid_to IS NULL
GROUP BY g.grant_dim,g.resource_type ORDER BY g.resource_type;

-- 应无结果。资产不再有本地主表，不按一次目录查询的结果清理资产。
SELECT g.grant_id, g.subject_id, g.resource_type, g.resource_id
FROM public.resource_grant g LEFT JOIN public.sys_role r ON r.role_id=g.subject_id
WHERE g.status='ACTIVE' AND g.subject_type='ROLE' AND (
  r.role_id IS NULL OR
  (left(r.code,9)='MIGRATED_' AND NOT EXISTS
     (SELECT 1 FROM public.sys_user_role ur WHERE ur.role_id=r.role_id))
  OR (g.resource_id IS NOT NULL AND (
    (g.resource_type='KNOWLEDGE_SET' AND NOT EXISTS (SELECT 1 FROM public.knowledge_set WHERE ks_id=g.resource_id))
    OR (g.resource_type='TOOL_SET' AND NOT EXISTS (SELECT 1 FROM public.tool_set WHERE tool_set_id=g.resource_id))
    OR (g.resource_type='ASSISTANT' AND NOT EXISTS (SELECT 1 FROM public.assistant_config WHERE config_id=g.resource_id))
    OR (g.resource_type='DATASOURCE' AND NOT EXISTS (SELECT 1 FROM public.datasource WHERE datasource_id=g.resource_id))
  ))
);
