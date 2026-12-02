"""工单域 ORM 模型（映射 m1_0006_workorder；06 §7、04 §9 主状态机）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow

# 04 §9 主状态机状态集（external_status 不做状态机，v1.4）
ST_CREATED = "CREATED"
ST_PENDING_ASSIGN = "PENDING_ASSIGN"
ST_PROCESSING = "PROCESSING"
ST_RESOLVED = "RESOLVED"
ST_CLOSED = "CLOSED"
ST_CANCELED = "CANCELED"

# purpose / 操作枚举（主单行 purpose 固定 CREATE）
P_CREATE = "CREATE"
P_APPEND = "APPEND"
P_CLOSE = "CLOSE"

CHANNEL_BUILTIN = "BUILTIN"
CHANNEL_HTTP = "HTTP"


class TicketBase(DeclarativeBase):
    pass


class TicketTarget(TicketBase):
    """ticket_target（06 §7.1）。"""

    __tablename__ = "ticket_target"

    target_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    target_code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    channel: Mapped[str] = mapped_column(String(16), default=CHANNEL_BUILTIN)
    params_json: Mapped[dict | None] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class WorkOrder(TicketBase):
    """work_order（06 §7.2；UX(incident_id, ticket_target_id, purpose) 主单唯一键）。"""

    __tablename__ = "work_order"

    work_order_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    biz_no: Mapped[str] = mapped_column(String(32), unique=True)
    incident_id: Mapped[int] = mapped_column(BigInteger)
    ticket_target_id: Mapped[int] = mapped_column(BigInteger)
    purpose: Mapped[str] = mapped_column(String(8), default=P_CREATE)
    status: Mapped[str] = mapped_column(String(16), default=ST_CREATED)
    severity: Mapped[str | None] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(256))
    analysis_run_id: Mapped[int | None] = mapped_column(BigInteger)
    analysis_version: Mapped[int | None] = mapped_column(Integer)
    payload_json: Mapped[dict | None] = mapped_column(JSON)
    external_status: Mapped[str | None] = mapped_column(String(64))
    external_no: Mapped[str | None] = mapped_column(String(128))
    external_synced_at: Mapped[datetime | None] = mapped_column()
    first_alert_at: Mapped[datetime | None] = mapped_column()
    recovered_at: Mapped[datetime | None] = mapped_column()
    biz_recovered_at: Mapped[datetime | None] = mapped_column()
    closed_at: Mapped[datetime | None] = mapped_column()
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class WorkOrderUpdate(TicketBase):
    """work_order_update（06 §7.3；UX(operation_key) 承担操作幂等）。"""

    __tablename__ = "work_order_update"

    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger)
    operation: Mapped[str] = mapped_column(String(8))            # CREATE/APPEND/CLOSE
    operation_key: Mapped[str] = mapped_column(String(320), unique=True)
    analysis_version: Mapped[int | None] = mapped_column(Integer)
    payload_json: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
