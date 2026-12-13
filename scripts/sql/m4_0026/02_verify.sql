-- 金仓，只读。复跑 01，确认版本为 m4_0026_role_resources、matched 消失、总数不变。
-- 紧接迁移时，每个新角色应有一个成员、零个功能权限和至少一条资源授权。
SELECT r.role_id, r.status,
       (SELECT count(*) FROM public.sys_user_role ur WHERE ur.role_id = r.role_id) AS members,
       (SELECT count(*) FROM public.sys_role_permission rp WHERE rp.role_id = r.role_id) AS permissions,
       (SELECT count(*) FROM public.resource_grant g
        WHERE g.subject_type = 'ROLE' AND g.subject_id = r.role_id AND g.status = 'ACTIVE') AS grants_count
FROM public.sys_role r WHERE r.created_by = 'm4_0026_role_resources';

-- 排查失去全部启用角色的账号。结果用于人工核对，不能自动补管理员权限。
SELECT u.sys_user_id FROM public.sys_user u
WHERE NOT EXISTS (
    SELECT 1 FROM public.sys_user_role ur
    JOIN public.sys_role r ON r.role_id = ur.role_id
    WHERE ur.user_id = u.sys_user_id AND r.status = 'ACTIVE'
);
