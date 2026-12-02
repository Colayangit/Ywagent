"""规则引擎（双 Schema 校验/三值求值/编译期 DAG/判定表）——M1 实现（02 §5）。

组件：
- RuleValidator：草稿宽松 / 发布严格双 Schema + 语义 + 编译（validator.py）；
- Evaluator：三值求值 + 持续时间判断（evaluator.py）；
- DurationJudge / Verdict / eval_all / eval_any / eval_not；
- verdict 判定表（verdict.py）；
- EvidenceSourcePort 取数端口（ports.py，适配器在 modules/rule_mgmt/adapter.py）。

禁止 eval（方案 §4.4）：规则=数据不是代码；禁止 import backend.core.modules（import-linter）。
"""

from __future__ import annotations

from typing import Any

from backend.core.engines.rule.evaluator import (  # noqa: F401
    DurationJudge,
    Evaluator,
    Verdict,
    eval_all,
    eval_any,
    eval_not,
)
from backend.core.engines.rule.validator import (  # noqa: F401
    OPERATORS,
    RELATIONSHIPS,
    RuleCompileError,
    RuleValidator,
    check_deps_dag,
    check_deps_graph,
)


class RuleEngine:
    """规则引擎门面（装载→校验→求值→输出三值结论与处置意图，02 §5.4）。"""

    def __init__(self) -> None:
        self.validator = RuleValidator()
        self.evaluator = Evaluator()

    def draft_validate(self, rule_draft: dict) -> list:
        return self.validator.draft_validate(rule_draft)

    def publish_validate(self, body: dict, deps: list[str] | None = None) -> list:
        return self.validator.publish_validate(body, deps)

    def compile(self, body: dict) -> dict:
        return self.validator.compile(body)

    def evaluate(self, rule_version_dict: dict, evidence_port: Any, window: dict) -> dict:
        return self.evaluator.evaluate(rule_version_dict, evidence_port, window)
