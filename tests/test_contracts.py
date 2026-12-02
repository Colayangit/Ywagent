"""契约与日志单测（M0-CI-04 / M0-SH-03）。

覆盖 scripts/check_contracts.py 主逻辑（错误码扫描、双 Schema、modules 横向依赖）
与 backend/shared/common/logging.py 脱敏（密码/Bearer/DSN/手机号/身份证）与
JSON 结构化字段。
"""

from __future__ import annotations

import json
import logging

import pytest

from backend.shared.common.logging import JsonFormatter, get_request_id, redact, request_id_var

CONTRACTS = __import__("pathlib").Path(__file__).resolve().parent.parent / "scripts" / "check_contracts.py"
import sys

sys.path.insert(0, str(CONTRACTS.parent))
import check_contracts  # noqa: E402


# ---------- M0-SH-03 脱敏 ----------

def test_redact_password_kv():
    assert redact("登录失败 password=Secret123!") == "登录失败 password=***"
    assert redact("Password: abc123 via passwd=x") == "Password: *** via passwd=***"


def test_redact_bearer_token():
    out = redact("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.e30.sig")
    assert "eyJhbGciOiJIUzI1NiJ9" not in out
    assert "Bearer" in out and "***" in out


def test_redact_dsn_password():
    out = redact("db: postgresql://ops:S3cret@db.local:5432/app")
    assert "S3cret" not in out
    assert "postgresql://ops:***@db.local:5432/app" in out


def test_redact_phone_and_idcard():
    assert redact("联系 13812345678") == "联系 1**********"
    out = redact("身份证 11010119900307777X")
    assert "11010119900307777X" not in out


def test_redact_plain_text_untouched():
    text = "普通日志文本 INC-20261130-000143 时间 2026-12-02T01:10:19Z"
    assert redact(text) == text


# ---------- M0-SH-03 结构化字段 ----------

def test_json_formatter_fields_and_redaction():
    request_id_var.set("req-42")
    logger = logging.getLogger("t.jsonfmt")
    logger.handlers[:] = []
    handler = _ListHandler()
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    logger.warning("query failed password=topsecret")
    payload = json.loads(handler.records[-1])
    for key in ("ts", "level", "logger", "msg", "request_id", "module"):
        assert key in payload
    assert payload["request_id"] == "req-42"
    assert "topsecret" not in payload["msg"]
    request_id_var.set("-")
    assert get_request_id() == "-"


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(self.format(record))


# ---------- M0-CI-04 check_contracts 主逻辑 ----------

def test_registered_codes_load():
    codes = check_contracts.load_registered_codes()
    assert "COMMON-1409" in codes
    assert "DIAG-1101" in codes


def test_scan_finds_known_literals():
    found = check_contracts.scan_error_code_literals()
    assert "COMMON-1409" in found  # errors.py 中真实使用
    # 业务编号 INC-20261130-000143 不得被当作错误码 INC-2026
    assert "INC-2026" not in found


def test_all_backend_codes_registered():
    assert check_contracts.check_error_codes() == []


def test_schemas_valid_and_draft_only_code():
    violations = check_contracts.check_schemas()
    assert violations == []
    draft_required = json.loads(
        (check_contracts.SCHEMAS / "diagnostic-rule.draft.schema.json").read_text("utf-8")
    )["required"]
    assert set(draft_required) == {"code"}  # v1.4 口径


def test_unregistered_code_detected(tmp_path):
    bad = tmp_path / "x.py"
    bad.write_text('raise ValueError("FAKE-9999")', encoding="utf-8")
    found = check_contracts.scan_error_code_literals(tmp_path)
    assert "FAKE-9999" in found
    # 主检查路径仍应为空（仅 tmp fixture 违规）
    assert check_contracts.check_error_codes() == []


def test_module_cross_imports_ok():
    assert check_contracts.check_module_cross_imports() == []


def test_module_cross_import_violation(tmp_path, monkeypatch):
    # 构造临时 backend 目录验证规则分支
    mod = tmp_path / "backend" / "core" / "modules"
    (mod / "alpha").mkdir(parents=True)
    (mod / "beta").mkdir()
    (mod / "alpha" / "svc.py").write_text(
        "from backend.core.modules.beta.views import x\n", encoding="utf-8"
    )
    (mod / "alpha" / "ok.py").write_text(
        "from backend.core.modules.beta.service import BetaService\n", encoding="utf-8"
    )
    (mod / "alpha" / "same.py").write_text(
        "from backend.core.modules.alpha.internal import y\n", encoding="utf-8"
    )
    monkeypatch.setattr(check_contracts, "BACKEND", tmp_path / "backend")
    violations = check_contracts.check_module_cross_imports()
    assert len(violations) == 1
    assert "beta.views" in violations[0]


def test_main_exit_zero():
    assert check_contracts.main() == 0
