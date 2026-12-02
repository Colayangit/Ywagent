"""输入指纹（02 §6.2 方案 §5.2 冻结）：七要素规范化 JSON（键排序、无空格）→ SHA-256。

七要素（任务卡 M1-DG-02）：incident_id、incident_revision（v1.4 口径取
incident.evidence_revision——状态迁移/复核只递增 revision，不触发重算）、
rule_version_id、rule_set_version（M1 无独立 release：取 rule_version.version）、
evidence_snapshot_hash、metric_window、executor_version。
任一要素变化指纹必变，不得复用旧分析结果。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(parts: dict[str, Any]) -> str:
    """规范化 JSON：键排序、分隔符紧凑、Unicode 原样。"""
    return json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_fingerprint(
    *,
    incident_id: int,
    incident_revision: int,
    rule_version_id: int,
    rule_set_version: int,
    evidence_snapshot_hash: str,
    metric_window: dict,
    executor_version: str,
) -> str:
    parts = {
        "incident_id": int(incident_id),
        "incident_revision": int(incident_revision),
        "rule_version_id": int(rule_version_id),
        "rule_set_version": int(rule_set_version),
        "evidence_snapshot_hash": evidence_snapshot_hash,
        "metric_window": metric_window,
        "executor_version": executor_version,
    }
    return hashlib.sha256(canonical_json(parts).encode("utf-8")).hexdigest()


def evidence_snapshot_hash(snapshot: dict) -> str:
    """证据快照 Hash（快照内容规范化序列化后 SHA-256）。"""
    return hashlib.sha256(canonical_json(snapshot).encode("utf-8")).hexdigest()
