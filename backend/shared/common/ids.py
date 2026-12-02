"""标识生成：ULID public_id 与 biz_no（README §4.2 双轨规则）。

- public_id：26 位 Crockford Base32 ULID，时序友好，全局唯一索引。
- biz_no：`{前缀}-{yyyyMMdd}-{6位当日序号}`；序号由 biz_no_seq 行级序列分配，
  本模块提供格式化函数，序号分配由仓储层在事务内取序列后传入。
"""

from __future__ import annotations

import secrets
import time

# Crockford Base32 字母表（ULID 规范）
_ENCODING = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

# 单调 ULID 状态（进程内；跨进程唯一性由 80 位随机段碰撞概率保证）
_last_ts_ms: int = -1
_last_rand: int = 0

# biz_no 前缀登记表（README §4.2）
BIZ_NO_PREFIXES: dict[str, str] = {
    "INC": "事件",
    "TCK": "工单",
    "JOB": "任务",
    "BLD": "图谱构建",
    "CS": "候选集",
    "RN": "运行",
    "DS": "数据源",
    "PRB": "探针",
    "REL": "发布",
    "ACT": "激活历史",
    "SES": "会话",
    "DOC": "文档",
    "MSG": "消息",
}


def new_public_id() -> str:
    """生成 26 位单调 ULID：10 位毫秒时间戳 + 16 位随机。

    单调性：同毫秒内自增随机段（ULID monotonic spec），
    保证同进程内生成序与字典序一致（README §4.2 时序友好前提）。
    """
    global _last_ts_ms, _last_rand
    ts_ms = time.time_ns() // 1_000_000
    if ts_ms == _last_ts_ms:
        rand = _last_rand + 1
        if rand >= 1 << 80:  # 80 位随机段溢出：进位到下一毫秒
            ts_ms += 1
            rand = int.from_bytes(secrets.token_bytes(10), "big")
    else:
        rand = int.from_bytes(secrets.token_bytes(10), "big")
    _last_ts_ms, _last_rand = ts_ms, rand
    ts_part = ""
    for _ in range(10):
        ts_part = _ENCODING[ts_ms % 32] + ts_part
        ts_ms //= 32
    rand_part = ""
    for _ in range(16):
        rand_part = _ENCODING[rand % 32] + rand_part
        rand //= 32
    return ts_part + rand_part


def is_valid_public_id(value: str) -> bool:
    """校验 ULID 形态：26 位、字符集合法。"""
    if len(value) != 26:
        return False
    return all(ch in _ENCODING for ch in value.upper())


def format_biz_no(prefix: str, date_str: str, seq: int) -> str:
    """格式化业务编号：`{前缀}-{yyyyMMdd}-{6位序号}`（例 INC-20261130-000143）。

    prefix: 登记表内的前缀（如 INC）；date_str: UTC 日期 yyyyMMdd；
    seq: 当日序号，由业务库 biz_no_seq 行级序列分配（1 起始）。
    """
    if prefix not in BIZ_NO_PREFIXES:
        raise ValueError(f"未登记的 biz_no 前缀: {prefix}")
    return f"{prefix}-{date_str}-{seq:06d}"


def parse_biz_no(biz_no: str) -> tuple[str, str, int]:
    """解析业务编号为 (前缀, yyyyMMdd, 序号)；不合法抛 ValueError。"""
    parts = biz_no.split("-")
    if len(parts) != 3:
        raise ValueError(f"biz_no 格式非法: {biz_no}")
    prefix, date_str, seq_str = parts
    if prefix not in BIZ_NO_PREFIXES or len(date_str) != 8 or not seq_str.isdigit():
        raise ValueError(f"biz_no 格式非法: {biz_no}")
    return prefix, date_str, int(seq_str)
