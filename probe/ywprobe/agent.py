"""探针主循环：心跳、采集、实时上报、补传、时钟偏差处理（03 §10.2）。

状态机（断网缓冲语义）：
- 在线且时钟正常：实时 reports；全部确认（FIRST/DUPLICATE）即删缓冲行；
  缓冲非空时先按 seq 升序 backfill，全部确认后恢复实时。
- 断网/失败：写 SQLite 缓冲，下轮重试；dropped_count 随心跳上报。
- 时钟偏差超限（心跳下发 clock_skew_s 超阈值）：只写缓冲并在心跳中报告，
  不发实时 reports。
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from datetime import datetime, timezone

from .buffer import Buffer
from .client import ProbeClient
from .collector import collect_snapshot, evaluate, ThresholdState
from .config import Config

log = logging.getLogger("ywprobe")
BACKFILL_BATCH = 500  # 03 §10.2：批次 ≤500 条
SKEW_LIMIT_MS = 60_000


class ProbeAgent:
    def __init__(self, cfg: Config, db_path: str, credential_path: str) -> None:
        self.cfg = cfg
        self.client = ProbeClient(cfg.platform_base_url, cfg.ca_file, credential_path,
                                  probe_id=cfg.raw.get("probe_id"))
        self.buffer = Buffer(db_path, cfg.buffer_max_rows, cfg.buffer_max_bytes)
        self.states: dict[str, ThresholdState] = {}
        self.clock_skew_ms = 0
        self._clock_limit_ms = SKEW_LIMIT_MS
        self._heartbeat_ok = False
        self._stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())

    def stop(self) -> None:
        self._stop.set()

    def heartbeat_once(self) -> None:
        body = {"pending": self.buffer.pending_count(),
                "dropped_count": self.buffer.dropped_count,
                "clock_skew_reported_ms": max(self.clock_skew_ms, 0)}
        self._heartbeat_ok = False
        data = self.client.heartbeat(body)
        server_time = datetime.fromisoformat(data["server_time"].replace("Z", "+00:00"))
        self.clock_skew_ms = round((server_time - datetime.now(timezone.utc)).total_seconds() * 1000)
        self._clock_limit_ms = int(data.get("clock_skew_s", SKEW_LIMIT_MS // 1000)) * 1000
        self._heartbeat_ok = True

    def collect_once(self) -> None:
        """采集 → 本地阈值判断 → 上报（在线实时 / 离线缓冲）。"""
        snap = collect_snapshot(self.cfg)
        events = evaluate(snap, self.cfg, self.states)
        rows = [{"kind": e["kind"], "captured_at": snap["captured_at"],
                 "payload": {**e, "host": snap["host"]}} for e in events]
        self._emit(rows)

    def _emit(self, rows: list[dict]) -> None:
        """实时上报或入缓冲（含补传优先逻辑，03 §10.2）。"""
        had_pending = self.buffer.pending_count() > 0
        for r in rows:  # 先落缓冲拿 seq，保证 seq 单调且断网不丢
            r["seq"] = self.buffer.append(r["kind"], r["captured_at"], r["payload"])
        if not self._online():
            return
        if had_pending:
            self._backfill_pending()
            return
        batch = self.buffer.take_ascending(BACKFILL_BATCH, 0)
        if batch is not None:
            self._push_live(batch.rows)

    def _online(self) -> bool:
        return self._heartbeat_ok and abs(self.clock_skew_ms) <= self._clock_limit_ms

    def _backfill_pending(self) -> bool:
        """缓冲非空先补传；全部确认后恢复实时。PROBE-1004 同样删行并记日志。"""
        batch_no = 0
        while True:
            batch = self.buffer.take_ascending(BACKFILL_BATCH, batch_no)
            if batch is None:
                return True
            try:
                resp = self.client.backfill(batch.batch_no, batch.rows)
            except Exception as exc:
                log.warning("backfill batch=%s failed: %s", batch.batch_no, exc)
                return False
            if not self._acknowledge(batch.rows, resp):
                return False
            batch_no += 1

    def _push_live(self, rows: list[dict]) -> None:
        if not rows or not self._online():
            return
        try:
            resp = self.client.reports(
                [{"seq": r["seq"], "kind": r["kind"], "captured_at": r["captured_at"],
                  "payload": r["payload"]} for r in rows])
            self._acknowledge(rows, resp)
        except Exception as exc:
            log.warning("live reports failed（已缓冲）: %s", exc)

    def _acknowledge(self, rows: list[dict], response: dict) -> bool:
        verdicts = ProbeClient.verdicts(response)
        removed = []
        for row in rows:
            seq = row["seq"]
            verdict = verdicts.get(seq)
            if verdict in ("FIRST", "DUPLICATE", "CONFLICT"):
                removed.append(seq)
            if verdict == "CONFLICT":
                log.error("PROBE-1004 conflict at seq=%s（本地行已删除）", seq)
        self.buffer.delete_seqs(removed)
        return len(removed) == len(rows)

    def run_forever(self) -> None:
        next_heartbeat = next_collect = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_heartbeat:
                try:
                    self.heartbeat_once()
                except Exception as exc:
                    log.warning("heartbeat failed: %s", exc)
                next_heartbeat = time.monotonic() + max(self.cfg.heartbeat_interval_s, 1)
            if now >= next_collect:
                try:
                    self.collect_once()
                except Exception as exc:
                    log.exception("collect failed: %s", exc)
                next_collect = time.monotonic() + self.cfg.collect_interval_s
            self._stop.wait(max(0.0, min(next_heartbeat, next_collect) - time.monotonic()))
        self.buffer.close()
        self.client.close()
