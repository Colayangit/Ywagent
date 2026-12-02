# AGENTS.md · AI 开发规范（全文级约定，方案 §14.4）

> 本文件面向所有 AI 与人类开发者。开发前必读；未经架构负责人确认，
> 不允许修改全局开发规范及公共接口契约。

## 1. 基本原则（十条）

1. 遵守已冻结的技术架构及目录结构（三王国：`backend/{shared,core,agent}` + `backend/bootstrap` 组合根）。
2. 未经审批不允许引入新框架、数据库或基础设施（依赖白名单见 TECH_STACK.md）。
3. 不允许重复实现已有公共组件（持久层、错误码、日志、EgressGuard、网关、任务引擎）。
4. 不允许擅自修改公共数据模型、接口协议及事件结构。
5. 不允许擅自重构其他负责人的模块（负责人分工见开发清单附注：A 平台/任务，B 告警/探针，C 诊断/智能体，D 前端）。
6. 禁止在 Router 中编写业务逻辑和数据库操作（Router 只做参数校验与 Service 调用）。
7. 禁止绕过统一权限、模型网关、工具执行器及任务引擎。
8. 禁止硬编码模拟数据代替真实业务逻辑。
9. 未实现的功能必须明确标记，不允许伪造成功结果（骨架层用 `NotImplementedError`/占位包注明）。
10. 所有异常遵循统一错误码（`contracts/schemas/errors.yaml` 唯一来源）和日志规范（01 §8）。

## 2. 王国与契约规则（v1.4）

- 依赖单向 `agent → shared ← core`；**agent 禁止 import core 内部实现**，
  王国间调用一律走 `backend/shared/contracts` 的 Protocol；`probe/` 不 import `backend`。
  CI 用 import-linter 强制（tests/test_layering.py + M0-CI-02）。
- 根 `contracts/`（schemas/openapi/rules）是机器契约；`backend/shared/contracts/` 是进程内
  Protocol。两者不是同一层；契约方法"进程内实现，拆服务时换 HTTP"，签名不变。
- agent 工具只调契约方法；身份只传 `run_token`，由 core authorization 解析 AuthContext。
- 确定性系统流程（接收/诊断/建单/发布/撤权/探针下发）禁入 MCP，留在 core 走事务与状态机。

## 3. 登记先行的公共目录

| 改动 | 必须先登记 |
|---|---|
| 新错误码 | `contracts/schemas/errors.yaml`（COMMON-0xxx=HTTP 同义；业务码 1xxx 起） |
| 新权限码 | `backend/shared/security/permissions.py`（03 §20） |
| 新周期任务 | `backend/core/workers/schedules.py` BEAT_REGISTRY（06 §13.10，CI 比对） |
| 新 Celery 任务 | `backend/core/workers/queues.py` TASK_ROUTES |
| 新文档/新模块 | 03 §0 模块清单、目录树、01 §3 三处一致 |

## 4. 开发流程（前 / 中 / 后）

**开发前**：阅读根目录 AGENTS.md → 目标模块 README 与 AGENTS.md → 当前任务卡与接口契约
（07 §2.0 端点总表）→ 检查可复用公共组件 → 明确允许修改范围。

**开发中**：
- 只修改任务涉及模块；接口向后兼容。
- 数据库变更必须带迁移脚本（`backend/core/migrations/`，经 shared_path_changes 审批）；
  遵守 06 §1 两库通用规则（可空激活键、方言 upsert、公共列 A/B/C 档位）。
- 外部调用必须配超时与异常处理；平台主动出站一律经 EgressGuard（`shared/security/egress.py`）。
- 权限、状态变更与外部写操作记录审计。
- 状态变更走状态机（04）；乐观锁用 `expected_revision`（CAS，冲突 COMMON-1409）。
- 异步工作经 TaskEngine.submit（事务内写 job，提交后投递）；外部写先 `mark_side_effect_started()`。

**开发后**：执行检查与测试 → 更新模块说明与接口文档 → 更新任务状态 →
记录新增依赖与已知问题 → 生成交付说明。

## 5. 标准任务卡（YAML 结构，方案 §14.4）

```yaml
task_id: INC-003            # <域>-<序号>，对应开发清单编号
owner: C                    # 负责人（A/B/C/D）
reviewer: A
base_commit: <sha>
branch: feat/inc-003
contract_version: "1.4"     # 文档集版本
module: core/modules/incident
depends_on: [M0-TK-02, M1-AL-04]
allowed_paths:              # 允许修改范围（白名单外改动需审批）
  - backend/core/modules/incident/
protected_paths:
  - backend/shared/
  - contracts/
shared_path_changes:        # 触碰公共目录的申请
  require_approval: true
  paths:
    - backend/core/migrations/versions/
test_commands:
  - python -m pytest tests/ -q
deliverables: [代码, 迁移脚本, 单测, 接口文档更新]
acceptance: <完成标准，抄开发清单对应行>
definition_of_done: [测试通过, 契约检查通过, 审计与权限覆盖]
status: TODO                # TODO/DOING/REVIEW/DONE
```

标准指令模板：**"阅读项目 AGENTS.md，按照 INC-003 任务卡完成开发，
不允许修改任务范围以外的文件。"**

## 6. 任务卡模板入库

模板文件随 M0-CI-06 落 `docs/templates/task-card.yaml`；本节为规范正文，
两者由 CI 比对一致。
