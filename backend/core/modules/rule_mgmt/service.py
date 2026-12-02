"""规则域 Service（RU-03，03 §10：草稿/发布双通道、回放、YAML 导入）。

- 草稿保存：draft Schema 宽松校验，违规记 validation_issues（RULE-1001 警告）照常保存；
- 发布：严格 Schema + 语义校验（RULE-1004/RULE-1002）+ DAG 循环检测（RULE-1003）
  → DRAFT → PUBLISHED（不可变：PUBLISHED 后 body 禁改，04 §6）；
- DISABLED ⇄ PUBLISHED：CAS revision（COMMON-1409）；
- 回放：对指定时间窗证据重跑 evaluate（M1 简版：单规则单窗口）；
- import-yaml：YAML 导入草稿（M1 导入直达，评审页 M3）。

Router 只做参数校验与调用本类（AGENTS 原则 6）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import yaml as pyyaml
from sqlalchemy import select

from backend.core.engines.rule.validator import RuleValidator, check_deps_graph
from backend.core.engines.rule.verdict import decide, rule_verdict_to_evidence_level
from backend.core.modules.rule_mgmt.adapter import ServiceEvidenceAdapter
from backend.core.modules.rule_mgmt.models import RuleRuleDep, RuleSet, RuleVersion
from backend.shared.common.errors import ApiError
from backend.shared.common.timeutil import utcnow

_validator = RuleValidator()


class RuleService:
    """规则域 Service（Router / worker 只经本类）。"""

    # ── 公开只读访问器（跨模块经 Service 取版本体；M1-DG 诊断编排使用）──
    def get_version(self, session: Any, rule_version_id: int) -> dict:
        """读版本体（不可变 body）；不存在 → RULE 域 404 兜底 COMMON-0404。"""
        rv = self._get(session, rule_version_id)
        return {
            "rule_version_id": rv.rule_version_id, "code": rv.code,
            "version": rv.version, "status": rv.status,
            "body": rv.body_json, "revision": rv.revision,
        }

    # ── 草稿（RU-01/03）────────────────────────────────────────────────
    def save_draft(self, session: Any, body: dict, *, user: str,
                   rule_deps: list[str] | None = None) -> dict:
        """保存草稿：draft Schema 校验 → issues 返回（不阻断保存）。

        仅请求体无法解析（非 dict / 缺 code）时抛 COMMON-0422。
        rule_deps：规则间依赖（规则编码列表），登记进 rule_rule_deps（不进 body_json，
        发布严格 Schema 顶层 additionalProperties=false 不接受未知键）。
        """
        if not isinstance(body, dict) or not isinstance(body.get("code"), str):
            raise ApiError("COMMON-0422", details={"field": "body", "reason": "unparseable"})
        issues = _validator.draft_validate(body)
        code = body["code"]
        rule_set = session.execute(
            select(RuleSet).where(RuleSet.name == code)
        ).scalar_one_or_none()
        if rule_set is None:
            rule_set = RuleSet(name=code, created_by=user)
            session.add(rule_set)
            session.flush()
        next_version = int(session.execute(
            select(RuleVersion.version).where(RuleVersion.rule_set_id == rule_set.rule_set_id)
            .order_by(RuleVersion.version.desc()).limit(1)
        ).scalar_one_or_none() or 0) + 1
        rv = RuleVersion(
            rule_set_id=rule_set.rule_set_id, version=next_version, code=code,
            body_json=body, status="DRAFT", created_by=user,
        )
        session.add(rv)
        session.flush()
        self._sync_deps(session, rv, rule_deps or [])
        return {
            "rule_version_id": rv.rule_version_id, "version": next_version,
            "status": rv.status, "validation_issues": issues,
        }

    def _sync_deps(self, session: Any, rv: RuleVersion, deps: list[str]) -> None:
        """登记 rule_deps（规则编码列表）为依赖边。"""
        if not isinstance(deps, list):
            raise ApiError("COMMON-0422", details={"field": "rule_deps"})
        for dep_code in deps:
            target = session.execute(
                select(RuleVersion).where(RuleVersion.code == dep_code)
                .order_by(RuleVersion.version.desc()).limit(1)
            ).scalar_one_or_none()
            if target is None:
                raise ApiError("COMMON-0422", details={"field": "rule_deps",
                                                       "missing": dep_code})
            session.add(RuleRuleDep(
                rule_version_id=rv.rule_version_id,
                depends_on_rule_version_id=target.rule_version_id,
                created_by="rule_mgmt",
            ))

    # ── 发布（不可变状态迁移）──────────────────────────────────────────
    def publish(self, session: Any, rule_version_id: int, *, user: str,
                expected_revision: int) -> dict:
        rv = self._get(session, rule_version_id)
        if rv.status == "PUBLISHED":
            raise ApiError("COMMON-1409", details={"resource": "rule_version",
                                                   "id": rule_version_id,
                                                   "reason": "already_published"})
        if rv.status != "DRAFT":
            raise ApiError("COMMON-1409", details={"resource": "rule_version",
                                                   "id": rule_version_id,
                                                   "reason": f"status={rv.status}"})
        self._cas(rv, expected_revision)
        issues = _validator.publish_validate(rv.body_json, deps=None)
        if issues:
            raise ApiError("RULE-1004" if any(i["code"] == "RULE-1004" for i in issues)
                           else "RULE-1002", details={"validation_issues": issues})
        # DAG 检测：本版本 + 依赖边全集（新边 = 本版本登记的 rule_deps）
        edges: dict[str, list[str]] = {}
        for dep in session.execute(select(RuleRuleDep)).scalars():
            edges.setdefault(str(dep.rule_version_id), []).append(
                str(dep.depends_on_rule_version_id))
        edges[str(rv.rule_version_id)] = [
            str(d.depends_on_rule_version_id) for d in session.execute(
                select(RuleRuleDep).where(RuleRuleDep.rule_version_id == rv.rule_version_id)
            ).scalars()]
        check_deps_graph(edges)
        rv.status = "PUBLISHED"
        rv.published_at = utcnow()
        rv.published_by = user
        rv.revision += 1
        return {"rule_version_id": rv.rule_version_id, "status": rv.status,
                "version": rv.version, "published_at": rv.published_at.isoformat()}

    def disable(self, session: Any, rule_version_id: int, *, user: str,
                expected_revision: int, enable: bool = False) -> dict:
        """PUBLISHED ⇄ DISABLED（CAS）。"""
        rv = self._get(session, rule_version_id)
        target = "PUBLISHED" if enable else "DISABLED"
        if enable and rv.status != "DISABLED":
            raise ApiError("COMMON-1409", details={"resource": "rule_version",
                                                   "id": rule_version_id,
                                                   "reason": f"status={rv.status}"})
        if not enable and rv.status != "PUBLISHED":
            raise ApiError("COMMON-1409", details={"resource": "rule_version",
                                                   "id": rule_version_id,
                                                   "reason": f"status={rv.status}"})
        self._cas(rv, expected_revision)
        rv.status = target
        rv.revision += 1
        return {"rule_version_id": rv.rule_version_id, "status": rv.status}

    def update_body(self, session: Any, rule_version_id: int, body: dict, *,
                    user: str) -> dict:
        """仅 DRAFT 允许改 body；PUBLISHED 不可变（修 = 新 DRAFT，04 §6）。"""
        rv = self._get(session, rule_version_id)
        if rv.status != "DRAFT":
            raise ApiError("RULE-1004", details={
                "reason": "immutable_published_body", "rule_version_id": rule_version_id})
        rv.body_json = body
        rv.revision += 1
        return {"rule_version_id": rv.rule_version_id, "status": rv.status}

    # ── 回放（M1 简版：单规则单窗口）──────────────────────────────────
    def replay(self, session: Any, rule_version_id: int, *,
               start: datetime, end: datetime, asset_id: int | None) -> dict:
        rv = self._get(session, rule_version_id)
        body = rv.body_json
        port = ServiceEvidenceAdapter(session)
        window = {"start": start, "end": end, "asset_id": asset_id}
        evaluator = _EvaluatorShim()
        result = evaluator.evaluate({"body": body}, port, window)
        topo = evaluator.topology_evidence(body, port, window)
        if topo["missing"]:
            result["missing_evidence"].append(topo["missing"])
        level = rule_verdict_to_evidence_level(
            result["verdict"],
            required_ready=not any(m["reason"] in ("query_failed", "attr_missing")
                                   for m in result["missing_evidence"]),
            supporting_ready=not result["missing_evidence"],
        )
        decision = decide(result["verdict"], level, suppressed=result["suppressed"])
        baseline = "SUSPECTED" if result["verdict"] == "TRUE" else (
            "NORMAL" if result["verdict"] == "FALSE" else "SUSPECTED")
        return {
            "rule_version_id": rule_version_id, "code": rv.code, "version": rv.version,
            "window": {"start": start.isoformat(), "end": end.isoformat(),
                       "asset_id": asset_id},
            "verdict": result["verdict"], "condition_details": result["condition_details"],
            "missing_evidence": result["missing_evidence"],
            "conclusion": decision.conclusion,
            "create_ticket_intent": decision.create_ticket_intent,
            "differs_from_baseline": decision.conclusion != baseline,
        }

    # ── YAML 导入（RU-05；M1 直达草稿，评审 M3）───────────────────────
    def import_yaml(self, session: Any, text: str, *, user: str,
                    rule_deps: list[str] | None = None) -> dict:
        try:
            body = pyyaml.safe_load(text)
        except pyyaml.YAMLError as exc:
            raise ApiError("COMMON-0422", details={"reason": "yaml_parse_failed",
                                                   "error": str(exc)}) from exc
        draft = self.save_draft(session, body, user=user, rule_deps=rule_deps)
        return {**draft, "imported": True}

    # ── 内部 ───────────────────────────────────────────────────────────
    @staticmethod
    def _get(session: Any, rule_version_id: int) -> RuleVersion:
        rv = session.get(RuleVersion, int(rule_version_id))
        if rv is None:
            raise ApiError("COMMON-0404", details={"rule_version_id": rule_version_id})
        return rv

    @staticmethod
    def _cas(rv: RuleVersion, expected_revision: int) -> None:
        if int(expected_revision) != int(rv.revision):
            raise ApiError("COMMON-1409", details={"resource": "rule_version",
                                                   "id": rv.rule_version_id,
                                                   "expected_revision": expected_revision,
                                                   "actual_revision": rv.revision})


class _EvaluatorShim:
    """engines.rule.Evaluator 门面（本模块内转发，避免顶层循环依赖命名遮蔽）。"""

    def evaluate(self, rule_version_dict: dict, port: Any, window: dict) -> dict:
        from backend.core.engines.rule.evaluator import Evaluator

        return Evaluator().evaluate(rule_version_dict, port, window)

    def topology_evidence(self, body: dict, port: Any, window: dict) -> dict:
        from backend.core.engines.rule.evaluator import Evaluator

        return Evaluator().topology_evidence(body, port, window)
