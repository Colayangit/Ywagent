"""探针骨架测试：config / buffer / 阈值判断 / seq 补传语义。"""

from __future__ import annotations

import os
import sys
import tempfile
import pathlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from ywprobe.buffer import Buffer  # noqa: E402
from ywprobe.collector import ThresholdState, evaluate  # noqa: E402
from ywprobe.config import ConfigError, load_config  # noqa: E402


def test_config_rejects_non_https(tmp_path):
    bad = tmp_path / "probe.yaml"
    bad.write_text("platform_base_url: http://ops.example.com\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(str(bad))


def test_config_ok_with_metrics(tmp_path):
    good = tmp_path / "probe.yaml"
    good.write_text(
        "platform_base_url: https://ops.example.com\n"
        "collect_interval_s: 15\n"
        "metrics:\n  cpu_percent: {warn_pct: 80}\n",
        encoding="utf-8",
    )
    cfg = load_config(str(good))
    assert cfg.collect_interval_s == 15
    assert cfg.platform_base_url == "https://ops.example.com"
    assert cfg.metrics["cpu_percent"]["warn_pct"] == 80


def test_buffer_seq_monotonic_and_trim():
    b = Buffer(os.path.join(tempfile.mkdtemp(), "b.db"), max_rows=3)
    for i in range(5):
        b.append("REPORT", f"2026-12-01T00:00:0{i}Z", {"i": i})
    assert b.pending_count() == 3          # 超限丢最旧
    assert b.dropped_count == 2            # 累计 dropped_count
    batch = b.take_ascending(500, batch_no=0)
    assert [r["seq"] for r in batch.rows] == sorted(r["seq"] for r in batch.rows)
    b.delete_seqs(batch.seqs)
    assert b.pending_count() == 0
    b.close()


def test_evaluate_alert_then_recovery():
    cfg = type("C", (), {"metrics": {"cpu_percent": {"warn_pct": 80}}})()
    states: dict[str, ThresholdState] = {}
    alert = evaluate({"cpu_percent": 90, "mem_percent": None, "disk_percent": None,
                      "disk_inode_percent": None}, cfg, states)
    assert alert == [{"kind": "ALERT", "metric": "cpu_percent", "value": 90, "limit": 80}]
    rec = evaluate({"cpu_percent": 50, "mem_percent": None, "disk_percent": None,
                    "disk_inode_percent": None}, cfg, states)
    assert rec == [{"kind": "RECOVERY", "metric": "cpu_percent", "value": 50, "limit": 80}]
