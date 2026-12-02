"""M1-RU 规则引擎单测（内存 fake port，不连库）。

覆盖（任务卡验收）：
- 冻结样例（方案 §4.4 DB_CONNECTION_PRESSURE v2）通过发布校验；
- 嵌套否定（any + not 嵌套）通过；空条件组拒（Schema + 代码双防线）；
- 参数错拒（between 上下界、exists 带 value、severity_min > conclusion、未登记操作符）；
- DAG 循环拒（RULE-1003）；eval 禁令（结构化表达式，无代码求值路径）；
- 三值真值表全组合（3^2 parametrize，ALL/ANY + NOT）；
- 持续时间判断三分支（TRUE/FALSE/UNKNOWN）+ 覆盖率/间隔边界；
- 判定表全格（3×3 矩阵 + MANUAL_REQUIRED + 抑制）；
- evaluate 端到端（fake port 已知序列；数据缺失 → UNKNOWN 绝不当 FALSE）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from backend.core.engines.rule.evaluator import (
    DurationJudge,
    Evaluator,
    Verdict,
    eval_all,
    eval_any,
    eval_not,
)
from backend.core.engines.rule.validator import (
    RuleCompileError,
    RuleValidator,
    check_deps_graph,
)
from backend.core.engines.rule.verdict import (
    HIGH,
    LOW,
    MEDIUM,
    RULE_VERDICT_TABLE,
    decide,
    rule_verdict_to_evidence_level,
)
from backend.shared.common.errors import ApiError

FIXTURE = Path(__file__).parent / "fixtures" / "db_connection_pressure.yaml"


def _frozen() -> dict:
    return yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))


_v = RuleValidator()


# ---------------------------------------------------------- RU-01 校验链

def test_frozen_sample_passes_publish() -> None:
    body = _frozen()
    assert _v.publish_validate(body) == []
    tree = _v.compile(body)
    assert tree["op"] == "ALL" and len(tree["children"]) == 2


def test_nested_negation_passes() -> None:
    body = _frozen()
    body["conditions"] = {
        "any": [
            {"metric": "db.connection_usage", "operator": "gte", "value": 90},
            {"not": {"alert_type": "db_acquire_timeout", "min_count": 1}},
        ],
    }
    assert _v.publish_validate(body) == []


def test_empty_group_rejected_double_line() -> None:
    # Schema 防线（发布严格：minItems=1 / oneOf 组键）
    body = _frozen()
    body["conditions"] = {"all": []}
    assert any(i["code"] == "RULE-1004" for i in _v.publish_validate(body))
    # 代码防线（compile 期 RuleCompileError）
    with pytest.raises(RuleCompileError):
        _v.compile({"all": []})
    with pytest.raises(RuleCompileError):
        eval_all([])


def test_bad_params_rejected() -> None:
    body = _frozen()
    body["conditions"] = {"all": [
        {"metric": "db.connection_usage", "operator": "between", "value": [90, 80]},
    ]}
    assert any(i["code"] == "RULE-1002" and "between" in i["message"]
               for i in _v.publish_validate(body))

    body["conditions"] = {"all": [{"asset_attr": "env", "operator": "exists", "value": "x"}]}
    assert any(i["code"] == "RULE-1002" and "exists" in i["message"]
               for i in _v.publish_validate(body))

    body["conditions"] = {"all": [
        {"metric": "db.connection_usage", "operator": "regex", "value": 1},
    ]}
    assert any(i["code"] in ("RULE-1002", "RULE-1004") for i in _v.publish_validate(body))

    body = _frozen()
    body["trigger"]["severity_min"] = "critical"
    body["conclusion"]["severity"] = "warning"
    assert any(i["code"] == "RULE-1002" for i in _v.publish_validate(body))


def test_unimplemented_field_rejected_on_publish_only() -> None:
    body = _frozen()
    body["evidence"]["required"].append("change_event")  # 草稿枚举含、发布不含
    assert _v.draft_validate(body) == []  # draft Schema 枚举放宽
    assert any(i["code"] == "RULE-1004" for i in _v.publish_validate(body))


def test_draft_half_baked_saved_with_issues() -> None:
    issues = _v.draft_validate({"code": "TESTRU_HALF"})  # 仅 code（P1-24 半成品可存）
    assert all(i["severity"] == "warning" for i in issues)


def test_dag_cycle_rejected() -> None:
    edges = {"A": ["B"], "B": ["C"], "C": ["A"]}
    with pytest.raises(ApiError) as exc:
        check_deps_graph(edges)
    assert exc.value.code == "RULE-1003"


def test_eval_banned_structured_only() -> None:
    """规则=数据不是代码：表达式字段被 Schema 拒绝 + 引擎源码无 eval/exec 调用。"""
    body = _frozen()
    body["conditions"] = {"all": [
        {"metric": "db.connection_usage", "operator": "gte", "value": 90},
        {"expression": "__import__('os').system('echo pwned')"},
    ]}
    issues = _v.publish_validate(body)
    assert issues  # 未登记字段/分支被拒
    for src in ("validator.py", "evaluator.py"):
        text = (Path(__file__).parent.parent / "backend/core/engines/rule" / src
                ).read_text(encoding="utf-8")
        assert "eval(" not in text and "exec(" not in text


# ---------------------------------------------------------- RU-02 三值执行器

def _vs(cond: bool) -> Verdict:
    return Verdict.TRUE if cond else Verdict.FALSE


@pytest.mark.parametrize("a,b", [(t, f) for t in Verdict for f in Verdict])
def test_truth_table_all_any_full_combination(a: Verdict, b: Verdict) -> None:
    # ALL：任一 FALSE → FALSE；全 TRUE → TRUE；否则 UNKNOWN
    expect_all = (Verdict.FALSE if Verdict.FALSE in (a, b)
                  else Verdict.TRUE if a is Verdict.TRUE and b is Verdict.TRUE
                  else Verdict.UNKNOWN)
    assert eval_all([a, b]) is expect_all
    # ANY：任一 TRUE → TRUE；全 FALSE → FALSE；否则 UNKNOWN
    expect_any = (Verdict.TRUE if Verdict.TRUE in (a, b)
                  else Verdict.FALSE if a is Verdict.FALSE and b is Verdict.FALSE
                  else Verdict.UNKNOWN)
    assert eval_any([a, b]) is expect_any


@pytest.mark.parametrize("v", list(Verdict))
def test_not_table(v: Verdict) -> None:
    expect = {Verdict.TRUE: Verdict.FALSE, Verdict.FALSE: Verdict.TRUE,
              Verdict.UNKNOWN: Verdict.UNKNOWN}[v]
    assert eval_not(v) is expect


def _pts(*specs: tuple[int, float]) -> list[dict]:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    return [{"ts": base + timedelta(seconds=s), "value": v} for s, v in specs]


def test_duration_true_branch() -> None:
    # 5 分钟窗口、覆盖率 100%、间隔 60s ≤ 90s → TRUE
    pts = _pts((0, 95), (60, 92), (120, 91), (180, 90), (240, 96), (300, 93))
    assert DurationJudge.judge(pts, 90, 300, 0.8, 90) is Verdict.TRUE


def test_duration_false_branch() -> None:
    pts = _pts((0, 95), (60, 88), (120, 91))  # 明确低于阈值
    assert DurationJudge.judge(pts, 90, 300, 0.8, 90) is Verdict.FALSE


def test_duration_unknown_branches() -> None:
    assert DurationJudge.judge([], 90, 300, 0.8, 90) is Verdict.UNKNOWN  # 无样本
    pts = _pts((0, 95), (60, 92))  # 跨度 60s < 300×0.8
    assert DurationJudge.judge(pts, 90, 300, 0.8, 90) is Verdict.UNKNOWN
    pts = _pts((0, 95), (60, 92), (240, 91), (300, 93))  # 间隔 180s > 90s
    assert DurationJudge.judge(pts, 90, 300, 0.8, 90) is Verdict.UNKNOWN
    pts = [{"ts": datetime(2026, 1, 1, tzinfo=UTC), "value": None}]  # 缺失值
    assert DurationJudge.judge(pts, 90, 300, 0.8, 90) is Verdict.UNKNOWN


# ---------------------------------------------------------- RU-04 判定表

@pytest.mark.parametrize("verdict", ["TRUE", "UNKNOWN", "FALSE"])
@pytest.mark.parametrize("level", [HIGH, MEDIUM, LOW])
def test_verdict_table_full_matrix(verdict: str, level: str) -> None:
    assert (verdict, level) in RULE_VERDICT_TABLE
    d = decide(verdict, level)
    if verdict == "TRUE":
        assert d.conclusion == "SUSPECTED" if level != LOW else d.conclusion == "INSUFFICIENT"
        assert d.create_ticket_intent is (level == HIGH)
        assert d.review_required is (level == MEDIUM)
    elif verdict == "UNKNOWN":
        assert d.conclusion in ("SUSPECTED", "INSUFFICIENT")
        assert not d.create_ticket_intent  # UNKNOWN 绝不建单
    else:
        assert d.conclusion == "NORMAL" and not d.create_ticket_intent


def test_verdict_manual_required_and_suppression() -> None:
    d = decide("TRUE", HIGH, multiple_candidates=True)
    assert d.conclusion == "MANUAL_REQUIRED" and d.review_required
    d = decide("TRUE", HIGH, substantive_contradiction=True)
    assert d.conclusion == "MANUAL_REQUIRED"
    d = decide("TRUE", HIGH, suppressed=True)  # 维护窗口：诊断照常、处置抑制
    assert d.conclusion == "SUSPECTED" and not d.create_ticket_intent
    d = decide("TRUE", MEDIUM, suppressed=True)
    assert d.conclusion == "SUSPECTED"  # 本就不建单，抑制无变化


def test_evidence_level_rule() -> None:
    assert rule_verdict_to_evidence_level("TRUE", required_ready=True,
                                          supporting_ready=True) == HIGH
    assert rule_verdict_to_evidence_level("TRUE", required_ready=True,
                                          supporting_ready=False) == MEDIUM
    assert rule_verdict_to_evidence_level("TRUE", required_ready=False,
                                          supporting_ready=True) == LOW
    assert rule_verdict_to_evidence_level("FALSE", required_ready=True,
                                          supporting_ready=True) == MEDIUM


# ---------------------------------------------------------- evaluate 端到端

class FakePort:
    """内存证据端口（已知序列注入）。"""

    def __init__(self, series: dict | None = None, count: int = 1,
                 topology: list | None = None) -> None:
        self.series = series
        self.count = count
        self.topology = topology

    def get_metric_series(self, *, metric_name, asset_id, start, end):
        return self.series

    def get_episode(self, *, alert_type, asset_id, start, end, severity_min=None):
        if self.count is None:
            return None
        return {"count": self.count, "max_severity": "high"}

    def get_topology_path(self, *, asset_id, relationship, direction, max_depth):
        return self.topology


def _window(seconds: int = 360) -> dict:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return {"start": start, "end": start + timedelta(seconds=seconds), "asset_id": 1}


def _series_over(threshold_gap_ok: bool = True) -> dict:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    gaps = [60] * 5 if threshold_gap_ok else [200, 60, 60]
    ts, pts = base, []
    for g in gaps:
        pts.append({"ts": ts, "value": 95.0, "quality": "OK"})
        ts += timedelta(seconds=g)
    pts.append({"ts": ts, "value": 95.0, "quality": "OK"})
    return {"points": pts}


def test_evaluate_frozen_sample_true() -> None:
    body = _frozen()
    port = FakePort(series=_series_over(), count=1,
                    topology=[])  # 拓扑路径空列表=已查询无路径（不缺证据）
    result = Evaluator().evaluate({"body": body}, port, _window())
    assert result["verdict"] == "TRUE"
    assert result["missing_evidence"] == []
    assert len(result["condition_details"]) == 2


def test_evaluate_missing_metric_is_unknown_never_false() -> None:
    body = _frozen()
    port = FakePort(series=None, count=1)  # 指标查询失败
    result = Evaluator().evaluate({"body": body}, port, _window())
    assert result["verdict"] == "UNKNOWN"  # 绝不当 FALSE
    assert any(m["source"] == "metric" for m in result["missing_evidence"])


def test_evaluate_no_samples_is_unknown() -> None:
    body = _frozen()
    body["conditions"] = {"all": [
        {"metric": "db.connection_usage", "operator": "gte", "value": 90,
         "duration_s": 300, "min_coverage_ratio": 0.8, "max_sample_gap_s": 90},
    ]}
    port = FakePort(series={"points": []}, count=0)
    result = Evaluator().evaluate({"body": body}, port, _window())
    assert result["verdict"] == "UNKNOWN"


def test_evaluate_not_group_and_suppression() -> None:
    body = _frozen()
    body["conditions"] = {
        "any": [
            {"metric": "db.connection_usage", "operator": "gte", "value": 90},
            {"not": {"alert_type": "db_acquire_timeout", "min_count": 1}},
        ],
    }
    port = FakePort(series={"points": [{"ts": datetime(2026, 1, 1, tzinfo=UTC),
                                        "value": 95.0, "quality": "OK"}]}, count=1)
    window = _window()
    window["in_maintenance_window"] = True
    body["exclusions"] = ["maintenance_window"]
    result = Evaluator().evaluate({"body": body}, port, window)
    assert result["verdict"] == "TRUE"
    assert result["suppressed"] is True
