"""权限码目录（backend/shared/security/permissions.py；03 §20）。

约定（03 §20）：新增权限码必须随代码评审登记进本文件；
FastAPI 依赖 `require_permission(code)` 按本目录校验；
菜单显隐按权限码判断，服务端操作权限独立校验。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionCode:
    """权限码登记项（登记进 sys_role_permission 的 code 取 value）。"""

    value: str      # 权限码，格式 <域>:<资源>[:<动作>]
    name: str       # 展示名
    stage: str      # 落地里程碑


# ── 平台功能权限（功能面；数据/工具/智能体授权走 resource_grant，03 §20）──
PLATFORM: tuple[PermissionCode, ...] = (
    PermissionCode("identity:manage", "用户与组织管理", "M0"),
    PermissionCode("authorization:manage", "角色与授权管理", "M0"),
    PermissionCode("audit:read", "审计查询", "M0"),
    PermissionCode("asset:manage", "资产管理", "M0"),
    PermissionCode("datasource:manage", "数据源管理", "M1"),
    PermissionCode("datasource:read", "数据源查询", "M1"),
    PermissionCode("datasource:write", "数据源维护（增删改/测试连接）", "M1"),
    PermissionCode("datasource:preview", "数据源查询预览", "M2"),
    PermissionCode("metric:read", "指标查询", "M1"),
    PermissionCode("topology:read", "图谱查询（活动版本/统计）", "M1"),
    PermissionCode("topology:build", "图谱构建任务管理", "M3"),
    PermissionCode("topology:publish", "图谱导入与发布", "M1"),
    PermissionCode("rule:manage", "规则管理", "M3"),
    PermissionCode("rule:read", "规则查询", "M1"),
    PermissionCode("rule:draft", "规则草稿保存与导入", "M1"),
    PermissionCode("rule:publish", "规则发布与停用", "M1"),
    PermissionCode("rule:replay", "规则回放", "M3"),
    PermissionCode("diagnosis:read", "诊断分析查询（列表/详情/证据/事实卡）", "M1"),
    PermissionCode("diagnosis:erev", "诊断结论修订", "M3"),
    PermissionCode("incident:read", "事件查询", "M1"),
    PermissionCode("incident:review", "事件复核", "M1"),
    PermissionCode("incident:manage", "事件处置（确认/关闭）", "M1"),
    PermissionCode("ticket:manage", "工单管理", "M1"),
    PermissionCode("ticket:read", "工单查询（列表/详情）", "M1"),
    PermissionCode("ticket:write", "工单流转与追加证据", "M1"),
    PermissionCode("ticket:close", "工单关闭", "M1"),
    PermissionCode("knowledge:manage", "知识库管理", "M2"),
    PermissionCode("knowledge:read", "知识检索（三通道检索入口）", "M2"),
    PermissionCode("probe:manage", "探针管理", "M1"),
    PermissionCode("probe:read", "探针查询（列表/详情）", "M1"),
    PermissionCode("release:manage", "发布管理", "M4"),
    PermissionCode("assistant:manage", "智能体发布管理", "M2"),
    PermissionCode("agent:chat", "智能体会话（发起消息/订阅事件/取消运行/选择候选）", "M2"),
    PermissionCode("job:read", "任务中心查询", "M0"),
    PermissionCode("job:retry", "任务重试", "M0"),
    PermissionCode("job:cancel", "任务取消", "M0"),
    PermissionCode("job:reconcile", "任务人工对账", "M0"),
    PermissionCode("outbox:read", "投递列表查询", "M0"),
    PermissionCode("outbox:reconcile", "投递人工对账", "M0"),
)


# ── 工具权限（agent 工具调用，ToolExecutor 鉴权；run_token → AuthContext 校验，02 §3）──
TOOL: tuple[PermissionCode, ...] = (
    PermissionCode("tool:incident:read", "工具：事件查询", "M2"),
    PermissionCode("tool:evidence:read", "工具：证据查询", "M2"),
    PermissionCode("tool:ticket:read", "工具：工单查询", "M2"),
    PermissionCode("tool:metric:read", "工具：指标查询", "M2"),
    PermissionCode("tool:graph:query", "工具：图谱模板查询", "M3"),
    PermissionCode("tool:knowledge:read", "工具：知识检索", "M2"),
    PermissionCode("tool:rule:read", "工具：规则查询", "M3"),
    PermissionCode("tool:datasource:query", "工具：数据源只读模板执行", "M2"),
)

ALL_PERMISSIONS: tuple[PermissionCode, ...] = PLATFORM + TOOL

BY_VALUE: dict[str, PermissionCode] = {p.value: p for p in ALL_PERMISSIONS}


def exists(code: str) -> bool:
    """权限码是否已登记（登记校验入口）。"""
    return code in BY_VALUE
