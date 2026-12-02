"""audit_log ORM 模型（06 §3.11：追加写，仅 created_at/created_by）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Identity, JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class AuditBase(DeclarativeBase):
    """audit 域独立 Base（仅映射，不定义 schema 演进）。"""


class AuditLog(AuditBase):
    """audit_log（06 §3.11）。追加写：只有 created_at/created_by，无 updated_*。"""

    __tablename__ = "audit_log"
    __table_args__ = {"schema": "public"}

    log_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_code: Mapped[str] = mapped_column(String(64))
    subject_type: Mapped[str | None] = mapped_column(String(16))
    subject_id: Mapped[str | None] = mapped_column(String(64))
    object_type: Mapped[str | None] = mapped_column(String(32))
    object_id: Mapped[str | None] = mapped_column(String(64))
    detail_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    result: Mapped[str] = mapped_column(String(16))  # SUCCESS / DENIED
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
