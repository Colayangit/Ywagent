"""assistant 域 ORM 模型（映射 m2_0004_assistant；06 §2.1）。

assistant_config（A 档）：智能体编制草稿。status 只记 DRAFT/PUBLISHED 编辑
生命周期；"线上用哪个版本"由 release_active_pointer(object_type=ASSISTANT)
投影（P1-11），发布快照在 release_record.snapshot_json（不可变）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, JSON, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class AssistantBase(DeclarativeBase):
    pass


class AssistantConfig(AssistantBase):
    """assistant_config（m2_0004_assistant；07 §2.0 端点总表）。"""

    __tablename__ = "assistant_config"

    config_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    # capability → route_key 映射（如 {"QA": "ROUTE_QA", "RCA": "ROUTE_RCA"}）
    capability_routes_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    # 数据范围（AC-02 数据维度）：检索允许的知识集清单
    knowledge_set_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    tool_enabled_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    prompt_template_ref: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")  # DRAFT/PUBLISHED
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
