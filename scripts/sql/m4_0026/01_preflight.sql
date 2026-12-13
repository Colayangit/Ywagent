-- 金仓，只读。升级前应为 m4_0025_knowledge_category。
SELECT current_database() AS db_name, version_num FROM public.alembic_version;

-- matched 为待迁移行，orphan 不参与角色转换。ACTIVE 包含尚未生效或已过期的记录。
SELECT CASE WHEN u.sys_user_id IS NULL THEN 'orphan' ELSE 'matched' END AS account_state,
       count(DISTINCT g.subject_id) AS subjects, count(*) AS grant_count
FROM public.resource_grant g
LEFT JOIN public.sys_user u ON u.sys_user_id = g.subject_id
WHERE g.subject_type = 'USER' AND g.status = 'ACTIVE'
  AND g.resource_type IN ('KNOWLEDGE_SET', 'TOOL_SET', 'ASSISTANT')
GROUP BY 1;

SELECT count(*) AS total_grants FROM public.resource_grant;
