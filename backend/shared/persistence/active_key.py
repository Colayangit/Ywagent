"""可空激活键工具（M0-DB-04，06 §1.1 R1）。

两库通用规则：活跃态唯一不用部分唯一索引，而用可空列 `active_key` +
普通唯一索引；激活=写入唯一串，终态=置 NULL（两库唯一索引都允许多个 NULL）。
"""

from __future__ import annotations

import secrets
import time
from typing import Any

_ENCODING = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def active_key_new(seed: str | None = None) -> str:
    """生成激活键唯一串：`{seed}:{毫秒时间戳:013x}:{6字节随机hex}`（seed 缺省用随机）。"""
    ts = time.time_ns() // 1_000_000
    rnd = secrets.token_hex(6)
    prefix = seed or "k"
    return f"{prefix}:{ts:x}:{rnd}"


def active_key_clear(row: Any) -> Any:
    """终态化：同一条 UPDATE 语义内置 active_key = NULL（这里在 ORM 单元上置空）。"""
    row.active_key = None
    return row


def activate(row: Any, key: str) -> Any:
    """激活：写入业务键（R1 命名 activate/deactivate 口径，06 §1.1）。"""
    row.active_key = key
    return row


def deactivate(row: Any) -> Any:
    """进入终态：active_key 置 NULL。"""
    return active_key_clear(row)
