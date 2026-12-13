-- 金仓只读核验。升级由 Alembic 执行，预期升级后两个孤立计数均为零。
SELECT current_database(), version_num FROM public.alembic_version;

SELECT count(*) AS orphan_role_grants FROM public.resource_grant g
WHERE g.subject_type='ROLE' AND g.status='ACTIVE' AND NOT EXISTS
    (SELECT 1 FROM public.sys_role r WHERE r.role_id=g.subject_id);

SELECT count(*) AS orphan_user_grants FROM public.resource_grant g
WHERE g.subject_type='USER' AND g.status='ACTIVE' AND NOT EXISTS
    (SELECT 1 FROM public.sys_user u WHERE u.sys_user_id=g.subject_id);

-- 逐项核实角色范围。通配会包含后续新增对象。
SELECT r.code, r.status, g.resource_type, count(*) AS active_rows,
       sum(CASE WHEN g.resource_id IS NULL THEN 1 ELSE 0 END) AS wildcard_rows
FROM public.resource_grant g JOIN public.sys_role r ON r.role_id=g.subject_id
WHERE g.subject_type='ROLE' AND g.status='ACTIVE'
GROUP BY r.code,r.status,g.resource_type ORDER BY 1,3;
