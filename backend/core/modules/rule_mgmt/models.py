"""规则域 ORM 模型（映射 m1_0004_rules；06 §13 规则域）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class RuleBase(DeclarativeBase):
    pass


class RuleSet(RuleBase):
    """rule_set（规则集；release 语义简化 v1.4：版本随 rule_version）。"""

    __tablename__ = "rule_set"

    rule_set_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str | None] = mapped_column(String(256))
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class RuleVersion(RuleBase):
    """rule_version（不可变版本体；04 §6 状态机 M1 子集 DRAFT/PUBLISHED/DISABLED）。"""

    __tablename__ = "rule_version"

    rule_version_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rule_set_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("rule_set.rule_set_id"))
    version: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(64))
    body_json: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")
    priority: Mapped[int] = mapped_column(Integer, default=100)
    published_at: Mapped[datetime | None] = mapped_column()
    published_by: Mapped[str | None] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class RuleRuleDep(RuleBase):
    """rule_rule_deps（规则间依赖边；DAG 检测数据来源，循环 → RULE-1003）。"""

    __tablename__ = "rule_rule_deps"

    rule_version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("rule_version.rule_version_id"), primary_key=True)
    depends_on_rule_version_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("rule_version.rule_version_id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
