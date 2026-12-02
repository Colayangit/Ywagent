"""规则校验链（RU-01，02 §5.1 RuleSchemaValidator/SemanticValidator/RuleCompiler）。

双 Schema（07 §7）：
- 草稿保存走 draft Schema（contracts/schemas/diagnostic-rule.draft.schema.json）：
  违规返回 validation_issues 列表（RULE-1001 警告项）而非失败——仅请求体无法解析时抛错；
- 发布走严格 Schema（diagnostic-rule.schema.json）+ 语义校验：
  Schema 违规 → RULE-1004；语义违规 → RULE-1002；DAG 循环 → RULE-1003。

禁止 eval（方案 §4.4）：表达式全部数据结构化，本模块递归遍历条件树，
任何分支都不存在代码求值路径；空条件组 compile 期抛 RuleCompileError（双防线，
Schema minItems=1 + 代码显式防御）。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from backend.shared.common.errors import ApiError

_CONTRACTS = Path(__file__).resolve().parents[4] / "contracts" / "schemas"

SEVERITY_ORDER = {"info": 0, "warning": 1, "high": 2, "critical": 3}

# 注册表（02 §5.5；发布语义校验白名单）
OPERATORS = {"gte", "gt", "lte", "lt", "eq", "neq", "between"}           # metric 条件
ASSET_OPERATORS = {"eq", "neq", "in", "not_in", "exists"}                # asset_attr 条件
RELATIONSHIPS = {"DEPENDS_ON", "CALLS", "DEPLOYED_ON"}
TOPOLOGY_DIRECTIONS = {"reverse", "forward"}
ACTION_TYPES = {"create_ticket"}
EVIDENCE_IMPLEMENTED = {"anchor_alert", "symptom_alert", "active_dependency"}
SUPPORTING_IMPLEMENTED = {"db_rejected_connections", "connection_pool_wait", "log_fragment"}
EXCLUSIONS_IMPLEMENTED = {"maintenance_window", "asset_disabled"}


class RuleCompileError(ValueError):
    """规则编译失败（空条件组/结构非法；运行期兜底）。"""


@lru_cache(maxsize=2)
def _load_schema(name: str) -> dict:
    return json.loads((_CONTRACTS / name).read_text(encoding="utf-8"))


def draft_schema() -> dict:
    return _load_schema("diagnostic-rule.draft.schema.json")


def publish_schema() -> dict:
    return _load_schema("diagnostic-rule.schema.json")


def _issue(code: str, path: str, message: str, severity: str = "error") -> dict:
    return {"code": code, "severity": severity, "path": path, "message": message}


def _iter_conditions(node: Any, path: str = "conditions"):
    """深度优先遍历条件树，产出 (kind, condition, path)；不含中间组。"""
    if not isinstance(node, dict):
        return
    for key in ("all", "any"):
        if key in node:
            for i, child in enumerate(node[key]):
                yield from _iter_condition_child(child, f"{path}.{key}[{i}]")
    if "not" in node:
        yield from _iter_condition_child(node["not"], f"{path}.not")


def _iter_condition_child(child: Any, path: str):
    if "all" in child or "any" in child or "not" in child:
        yield from _iter_conditions(child, path)
    elif "metric" in child:
        yield ("metric", child, path)
    elif "alert_type" in child:
        yield ("alert_type", child, path)
    elif "asset_attr" in child:
        yield ("asset_attr", child, path)
    else:
        yield ("unknown", child, path)


class RuleValidator:
    """双 Schema + 语义 + 编译校验链（发布严格 / 草稿宽松）。"""

    # ── 草稿（宽松；违规记 issues 不阻断保存）────────────────────────────
    def draft_validate(self, body: dict) -> list[dict]:
        """draft Schema 校验 → validation_issues（RULE-1001 警告）。

        半成品可保存（07 §7 草稿保存契约）；仅结构上完全无法解析时由调用方
        处理为保存失败。
        """
        validator = Draft202012Validator(draft_schema())
        issues: list[dict] = []
        for err in validator.iter_errors(body):
            issues.append(_issue(
                "RULE-1001", "$." + ".".join(str(p) for p in err.absolute_path),
                err.message, severity="warning",
            ))
        # 未知顶层字段 → x_extensions 透传警告（draft Schema additionalProperties: true 放行）
        known = set(draft_schema()["properties"])
        for key in body:
            if key not in known and key != "x_extensions":
                issues.append(_issue(
                    "RULE-1001", f"$.{key}",
                    f"未知字段 {key} 透传保存至 x_extensions 扩展区（发布前需确认）",
                    severity="warning",
                ))
        return issues

    # ── 发布（严格 Schema + 语义 + 编译）────────────────────────────────
    def publish_validate(self, body: dict, deps: list[str] | None = None) -> list[dict]:
        """发布校验：违规返回 issues；同时执行编译（空组 → RuleCompileError 上抛）。"""
        issues: list[dict] = []
        validator = Draft202012Validator(publish_schema())
        schema_errors = sorted(validator.iter_errors(body), key=lambda e: list(e.absolute_path))
        for err in schema_errors:
            issues.append(_issue(
                "RULE-1004", "$." + ".".join(str(p) for p in err.absolute_path), err.message,
            ))
        if schema_errors:
            return issues  # 结构非法时语义校验无意义
        issues.extend(self.semantic_validate(body))
        self.compile(body)  # 空条件组等 → RuleCompileError（双防线代码侧）
        if deps:
            check_deps_dag(deps)
        return issues

    # ── 语义校验（07 §7 附加规则逐项）──────────────────────────────────
    def semantic_validate(self, body: dict) -> list[dict]:
        issues: list[dict] = []
        # 1. 操作符/关系类型注册表 + between 上下界（附加规则 2/5/7）
        for kind, cond, path in _iter_conditions(body.get("conditions", {})):
            if kind == "metric":
                op = cond.get("operator")
                if op not in OPERATORS:
                    issues.append(_issue("RULE-1002", f"$.{path}.operator",
                                         f"操作符 {op} 未登记（metric 注册表：{sorted(OPERATORS)}）"))
                if op == "between":
                    v = cond.get("value")
                    if not (isinstance(v, list) and len(v) == 2 and v[0] <= v[1]):
                        issues.append(_issue("RULE-1002", f"$.{path}.value",
                                             "between 需两个数且 lo ≤ hi"))
            elif kind == "asset_attr":
                op = cond.get("operator")
                if op not in ASSET_OPERATORS:
                    issues.append(_issue("RULE-1002", f"$.{path}.operator",
                                         f"操作符 {op} 未登记（asset_attr 注册表）"))
                if op == "exists" and "value" in cond:
                    issues.append(_issue("RULE-1002", f"$.{path}.value",
                                         "asset_attr exists 禁止携带 value"))
            elif kind == "unknown":
                issues.append(_issue("RULE-1002", f"$.{path}", "条件分支无法识别（非 metric/alert_type/asset_attr）"))

        topo = body.get("topology")
        if topo is not None:
            if topo.get("relationship") not in RELATIONSHIPS:
                issues.append(_issue("RULE-1002", "$.topology.relationship",
                                     f"关系类型未登记（{sorted(RELATIONSHIPS)}）"))
            if topo.get("direction") not in TOPOLOGY_DIRECTIONS:
                issues.append(_issue("RULE-1002", "$.topology.direction",
                                     f"方向未登记（{sorted(TOPOLOGY_DIRECTIONS)}）"))

        # 附加规则 4：trigger.severity_min ≤ conclusion.severity
        sev_min = (body.get("trigger") or {}).get("severity_min")
        sev_con = (body.get("conclusion") or {}).get("severity")
        if sev_min and sev_con and SEVERITY_ORDER[sev_min] > SEVERITY_ORDER[sev_con]:
            issues.append(_issue("RULE-1002", "$.trigger.severity_min",
                                 f"severity_min({sev_min}) > conclusion.severity({sev_con})"))

        # 附加规则 2：time.max_delay_s ≥ min_delay_s
        t = body.get("time") or {}
        if "min_delay_s" in t and "max_delay_s" in t and t["max_delay_s"] < t["min_delay_s"]:
            issues.append(_issue("RULE-1002", "$.time", "max_delay_s ≥ min_delay_s"))

        # 发布版证据/action 白名单（未实现字段禁发布 RULE-1004）
        ev = body.get("evidence") or {}
        for item in ev.get("required", []):
            if item not in EVIDENCE_IMPLEMENTED:
                issues.append(_issue("RULE-1004", "$.evidence.required",
                                     f"证据 {item} 未实现，禁止发布"))
        for item in ev.get("supporting", []):
            if item not in SUPPORTING_IMPLEMENTED:
                issues.append(_issue("RULE-1004", "$.evidence.supporting",
                                     f"支持证据 {item} 未实现，禁止发布"))
        for i, act in enumerate(body.get("actions", [])):
            if act.get("type") not in ACTION_TYPES:
                issues.append(_issue("RULE-1004", f"$.actions[{i}].type",
                                     f"动作 {act.get('type')} 未实现，禁止发布（首期仅 create_ticket）"))
        for i, item in enumerate(body.get("exclusions", [])):
            if item not in EXCLUSIONS_IMPLEMENTED:
                issues.append(_issue("RULE-1004", f"$.exclusions[{i}]",
                                     f"排除项 {item} 未实现，禁止发布"))
        return issues

    # ── 编译（表达式树；禁止 eval，全数据结构化）────────────────────────
    def compile(self, body: dict) -> dict:
        """编译为内部表达式树；空条件组抛 RuleCompileError（运行期兜底）。

        入参兼容完整规则 body（取 conditions 键）或直接给条件组 dict。
        """
        node = body.get("conditions") if "conditions" in body else body
        if not isinstance(node, dict):
            raise RuleCompileError("conditions: 条件组缺失或非对象")
        return self._compile_group(node, "conditions")

    def _compile_group(self, node: dict, path: str) -> dict:
        keys = [k for k in ("all", "any", "not") if k in node]
        if len(keys) != 1:
            raise RuleCompileError(f"{path}: 条件组必须恰好一个组合键（all/any/not），实得 {keys}")
        key = keys[0]
        if key == "not":
            child = node["not"]
            sub = (self._compile_group(child, f"{path}.not")
                   if "all" in child or "any" in child or "not" in child
                   else self._compile_leaf(child, f"{path}.not"))
            return {"op": "NOT", "child": sub}
        children = node[key]
        if not children:  # 空条件组防御（Schema minItems=1 之外的代码侧第二防线）
            raise RuleCompileError(f"{path}: 空条件组被拒绝")
        compiled = []
        for i, child in enumerate(children):
            if "all" in child or "any" in child or "not" in child:
                compiled.append(self._compile_group(child, f"{path}.{key}[{i}]"))
            else:
                compiled.append(self._compile_leaf(child, f"{path}.{key}[{i}]"))
        return {"op": key.upper(), "children": compiled}

    def _compile_leaf(self, cond: dict, path: str) -> dict:
        if "metric" in cond:
            return {"op": "METRIC", "cond": cond, "path": path}
        if "alert_type" in cond:
            return {"op": "ALERT", "cond": cond, "path": path}
        if "asset_attr" in cond:
            return {"op": "ASSET_ATTR", "cond": cond, "path": path}
        raise RuleCompileError(f"{path}: 条件分支无法识别（非 metric/alert_type/asset_attr）")


def check_deps_dag(deps: list[str]) -> None:
    """单规则依赖列表自检（重复依赖视为异常引用）。"""
    if len(set(deps)) != len(deps):
        raise ApiError("RULE-1003", details={"deps": deps})


def check_deps_graph(edges: dict[str, list[str]]) -> None:
    """规则间依赖 DAG 检测（rule_version_id → depends_on 列表）；存在环 → RULE-1003。"""
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in edges}
    path: list[str] = []

    def dfs(n: str) -> None:
        color[n] = GRAY
        path.append(n)
        for m in edges.get(n, []):
            if color.get(m, WHITE) == GRAY:
                cycle = path[path.index(m):] + [m]
                raise ApiError("RULE-1003", details={"cycle": cycle})
            if color.get(m, WHITE) == WHITE:
                dfs(m)
        path.pop()
        color[n] = BLACK

    for n in edges:
        if color[n] == WHITE:
            dfs(n)
