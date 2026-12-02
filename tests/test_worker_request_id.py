"""M0-SH-04 单测：Celery 任务执行期间日志带 request_id，结束后 contextvar 清理。"""

from __future__ import annotations

import logging

import pytest

from backend.core.workers.tasks import job_scans  # noqa: F401  注册任务
from backend.shared.common.logging import (
    JsonFormatter,
    RequestContextFilter,
    get_request_id,
    request_id_var,
)


@pytest.fixture()
def log_capture():
    handler_logs: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            RequestContextFilter().filter(record)
            handler_logs.append(record)

    root = logging.getLogger()
    old_level = root.level
    cap = Capture()
    root.addHandler(cap)
    root.setLevel(logging.INFO)
    yield handler_logs
    root.removeHandler(cap)
    root.setLevel(old_level)


def test_context_task_restores_and_cleans(monkeypatch):
    """通过 ContextTask 同步调用任务：kwargs 恢复 request_id，结束后 reset。"""
    from backend.core.workers.base import ContextTask
    from backend.core.workers.celery_app import celery_app

    seen: dict[str, str] = {}

    @celery_app.task(base=ContextTask, name="test.ctx_probe")
    def ctx_probe(**kwargs):
        seen["request_id"] = get_request_id()
        return "ok"

    ctx_probe.apply(kwargs={"request_id": "req-abc-1"}).get()
    assert seen["request_id"] == "req-abc-1"
    assert get_request_id() == "-"  # 任务结束后 contextvar 已清理


def test_json_formatter_contains_request_id():
    formatter = JsonFormatter()
    request_id_var.set("req-json-9")
    record = logging.LogRecord("t", logging.INFO, "p", 1, "hello", None, None)
    import json

    payload = json.loads(formatter.format(record))
    assert payload["request_id"] == "req-json-9"
    assert {"ts", "level", "logger", "msg", "request_id", "module"} <= set(payload)
    request_id_var.set("-")
