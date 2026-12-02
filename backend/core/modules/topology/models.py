"""topology 域 ORM 模型（graph_build；映射 m1_0008_asset_release，06 §9.4、04 §7）。

status 只记构建生命周期（BUILDING/VALIDATING/READY/FAILED/ABORTED/PURGING/PURGED）；
ACTIVE/SUPERSEDED 是 release_active_pointer 的投影，不落本列（P1-11）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Integer, JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class TopologyBase(DeclarativeBase):
    pass


class GraphBuild(TopologyBase):
    """graph_build（06 §9.4，04 §7 状态机）。"""

    __tablename__ = "graph_build"

    build_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    biz_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    status: Mapped[str] = mapped_column(String(16), default="BUILDING")
    node_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)
    validate_report_json: Mapped[dict | None] = mapped_column(JSON)
    orphan_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    source_snapshot_id: Mapped[str | None] = mapped_column(String(64))
    published_at: Mapped[datetime | None] = mapped_column()
    superseded_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
