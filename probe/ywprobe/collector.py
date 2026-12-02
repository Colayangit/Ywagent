"""psutil 采集 + 本地阈值判断（03 §10.2）。

越线产生 ALERT，回落产生 RECOVERY；判断在探针本地完成，
平台不参与阈值计算。采集项：cpu/mem/disk 使用率与 inode、网络、进程存活。
"""

from __future__ import annotations

import datetime as _dt
import socket
from dataclasses import dataclass

import psutil


def _utcnow() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ThresholdState:
    """一个指标的状态（简单迟滞：越线记 ALERT，回落记 RECOVERY）。"""

    key: str
    warned: bool = False


def collect_snapshot(cfg) -> dict:
    """一轮采集快照（captured_at 为 UTC，03 §10.2）。"""
    du = psutil.disk_usage("/")
    fs = du.fstype if hasattr(du, "fstype") else ""  # noqa: F841 保留待字段化
    inodes = None
    try:  # inode 使用率（部分文件系统不可得则为 None）
        st = psutil.disk_io_counters()  # noqa: F841 触发可用性检查
        inodes = _inode_usage("/")
    except Exception:
        inodes = None
    return {
        "host": socket.gethostname(),
        "captured_at": _utcnow(),
        "cpu_percent": psutil.cpu_percent(interval=None),
        "mem_percent": psutil.virtual_memory().percent,
        "disk_percent": du.percent,
        "disk_inode_percent": inodes,
        "net_sent_bytes": psutil.net_io_counters().bytes_sent,
        "net_recv_bytes": psutil.net_io_counters().bytes_recv,
        "process_alive": {
            str(p): _pid_alive(v) for p, v in (cfg.metrics.get("process") or {}).items()
        },
        "log_keyword_hit": _match_keywords(cfg.log_keywords),
    }


def evaluate(snapshot: dict, cfg, states: dict[str, ThresholdState]) -> list[dict]:
    """按 cfg.metrics 阈值本地判断，返回 ALERT/RECOVERY 事件列表。"""
    events: list[dict] = []
    simple = {
        "cpu_percent": snapshot["cpu_percent"],
        "mem_percent": snapshot["mem_percent"],
        "disk_percent": snapshot["disk_percent"],
        "disk_inode_percent": snapshot["disk_inode_percent"],
    }
    for key, value in simple.items():
        limit = (cfg.metrics.get(key) or {}).get("warn_pct")
        if limit is None or value is None:
            continue
        st = states.setdefault(key, ThresholdState(key=key))
        if value >= limit and not st.warned:
            st.warned = True
            events.append({"kind": "ALERT", "metric": key, "value": value, "limit": limit})
        elif value < limit and st.warned:
            st.warned = False
            events.append({"kind": "RECOVERY", "metric": key, "value": value, "limit": limit})
    return events


def _inode_usage(path: str) -> float | None:
    import os

    st = os.statvfs(path)
    if st.f_files == 0:
        return None
    return round(100.0 * (st.f_files - st.f_freen) / st.f_files, 2)


def _pid_alive(target) -> bool:
    try:
        return psutil.pid_exists(int(target))
    except (TypeError, ValueError):
        return False


def _match_keywords(keywords: list[str]) -> dict[str, int]:
    if not keywords:
        return {}
    counts = {k: 0 for k in keywords}
    try:
        with open("/var/log/messages", "r", errors="ignore") as fh:
            tail = fh.readlines()[-2000:]
        for line in tail:
            for k in keywords:
                if k in line:
                    counts[k] += 1
    except OSError:
        pass
    return counts
