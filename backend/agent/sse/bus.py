"""SseBus：SSE 事件缓冲（M2-SSE-01；02 §1.8、07 §4 定案）。

- Redis Stream key `sse:run:{run_id}`；entry ID 显式传 `0-{seq}`（Redis 只要求
  ID 递增，允许毫秒段为 0；v1.3 fixed_epoch_ms/ops:sse:epoch 已删除，P0-13）。
- sequence 由运行 run 的进程按 agent_run.sse_last_seq 分配（从 1 开始单调递增），
  本 bus 只负责按调用方给定 seq 写入——seq 分配与回写 sse_last_seq 属
  AgentRuntime emit 路径。
- 续传：`Last-Event-ID: N` → replay(run_id, N) 内部执行 XRANGE 独占下界
  `(0-N`，从 N+1 开始补发（07 §4）。
- 缓冲过期：每次 publish 后 EXPIRE，TTL 取 settings.sse_buffer_ttl_s
  （默认 3600s=1h，OPS_SSE_BUFFER_TTL_S 可配；07 §4 run 结束后 1800s 由
  调用方在终态后显式传 ttl_s 收紧）。
- 心跳：SSE 注释行 `:hb` 由 HTTP 层生成（每 15s，不带 id，不占 sequence），
  不经本 bus。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SseEvent:
    """一条缓冲事件（sequence 与 SSE id 同值；07 §4）。"""

    sequence: int
    event: str
    payload: dict[str, Any]


class SseBus:
    """Redis Stream 事件缓冲（同步客户端；HTTP 层另行包成 async 生成器）。"""

    def __init__(self, redis_client: Any = None, ttl_s: int | None = None) -> None:
        self._redis = redis_client
        self._ttl_s = ttl_s

    # ---- 基础设施 -----------------------------------------------------------

    @staticmethod
    def key(run_id: str | int) -> str:
        return f"sse:run:{run_id}"

    def _client(self) -> Any:
        if self._redis is None:
            import redis as redis_lib

            from backend.settings import get_settings

            url = get_settings().redis_url
            if not url:
                raise RuntimeError("REDIS_URL 未配置，SseBus 无法连接 Redis")
            self._redis = redis_lib.Redis.from_url(url, decode_responses=True)
        return self._redis

    def _ttl(self) -> int:
        if self._ttl_s is not None:
            return self._ttl_s
        from backend.settings import get_settings

        return get_settings().sse_buffer_ttl_s

    # ---- 发布 ---------------------------------------------------------------

    def publish(self, run_id: str | int, seq: int, event: str, payload: dict[str, Any]) -> str:
        """写入一条事件，entry ID 显式 `0-{seq}`；随后刷新缓冲 TTL。

        seq 非单调（等于或小于 Stream 内已有最大 ID）时 Redis 会拒绝 XADD，
        此处收敛为 ValueError（去重/乱序防护，调用方按 bug 处理）。
        """
        client = self._client()
        entry_id = f"0-{int(seq)}"
        try:
            added = client.xadd(
                self.key(run_id),
                {"event": event, "payload": json.dumps(payload, ensure_ascii=False)},
                id=entry_id,
            )
        except Exception as exc:  # noqa: BLE001 —— redis 异常文案含 ResponseError
            raise ValueError(f"sse sequence 非单调递增: {entry_id} ({exc})") from exc
        client.expire(self.key(run_id), self._ttl())
        return str(added)

    # ---- 续传 ---------------------------------------------------------------

    def last_event(self, run_id: str | int) -> SseEvent | None:
        rows = self._client().xrevrange(self.key(run_id), count=1)
        return self._parse(*rows[0]) if rows else None

    def replay(self, run_id: str | int, after_seq: int) -> list[SseEvent]:
        """XRANGE 独占下界 `(0-{after_seq}`：返回 sequence > after_seq 的事件。

        `after_seq=0`（首次连接）返回从 1 起的全部缓冲事件；
        缓冲已过期返回空列表（HTTP 层按 07 §4 三场景语义处理）。
        """
        client = self._client()
        rows = client.xrange(self.key(run_id), min=f"(0-{int(after_seq)}", max="+")
        return [self._parse(entry_id, fields) for entry_id, fields in rows]

    @staticmethod
    def _parse(entry_id: str, fields: dict[str, str]) -> SseEvent:
        sequence = int(str(entry_id).split("-", 1)[1])
        payload = json.loads(fields.get("payload") or "{}")
        return SseEvent(sequence=sequence, event=str(fields.get("event") or ""), payload=payload)
