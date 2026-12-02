"""王国分层守护（目录树 v1.1 / 01 §2.1）：文本级 import 检查，防依赖反向。

- agent 包源码禁止出现 `from core` / `import core`（及 backend.core 变体）：
  agent 只能经 backend/shared/contracts 调用 core。
- shared 包源码禁止 import core / agent：shared 是两王国唯一交集，
  组合根（感知实现）唯一位于 backend/bootstrap。
"""

from __future__ import annotations

import re

from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"

# 行级 import 语句匹配（忽略 docstring/注释中的文字说明）
FORBIDDEN_IMPORT_RE = re.compile(
    r"^\s*(?:from|import)\s+(?:backend\.)?(?:core|agent)\b", re.MULTILINE
)

EXCLUDED_NAMES = {"__pycache__"}


def _py_files(package: Path) -> list[Path]:
    return [p for p in sorted(package.rglob("*.py")) if not any(d in EXCLUDED_NAMES for d in p.parts)]


def test_agent_never_imports_core():
    agent_pkg = BACKEND / "agent"
    assert agent_pkg.is_dir(), "backend/agent 缺失"
    violations: list[str] = []
    for f in _py_files(agent_pkg):
        text = f.read_text(encoding="utf-8")
        m = FORBIDDEN_IMPORT_RE.search(text)
        if m:
            violations.append(f"{f}: {m.group(0).strip()!r}")
    assert not violations, "agent 反向依赖 core 违例:\n" + "\n".join(violations)


def test_shared_never_imports_core_or_agent():
    shared_pkg = BACKEND / "shared"
    assert shared_pkg.is_dir(), "backend/shared 缺失"
    violations: list[str] = []
    for f in _py_files(shared_pkg):
        text = f.read_text(encoding="utf-8")
        m = FORBIDDEN_IMPORT_RE.search(text)
        if m:
            violations.append(f"{f}: {m.group(0).strip()!r}")
    assert not violations, "shared 反向依赖 core/agent 违例:\n" + "\n".join(violations)


def test_three_kingdoms_exist():
    for name in ("shared", "core", "agent"):
        assert (BACKEND / name).is_dir(), f"backend/{name} 缺失"
    # 关键锚点
    assert (BACKEND / "shared" / "contracts" / "contracts.py").is_file()
    assert (BACKEND / "core" / "modules").is_dir()
    assert (BACKEND / "core" / "engines").is_dir()
    assert (BACKEND / "core" / "migrations").is_dir()
    assert (BACKEND / "agent" / "mcp").is_dir()
