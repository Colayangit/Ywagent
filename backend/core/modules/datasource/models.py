"""数据源域 ORM 模型（映射 m1_0003_metric_ds 的 datasource 表；任务卡 DS-01）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow


class DatasourceBase(DeclarativeBase):
    pass


class Datasource(DatasourceBase):
    """datasource（type TABLE/HTTP；TABLE 连接器 M1-DS-02 落地）。"""

    __tablename__ = "datasource"

    datasource_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    type: Mapped[str] = mapped_column(String(16))                 # TABLE/HTTP
    params_json: Mapped[dict] = mapped_column(JSON)
    credential_ref: Mapped[int | None] = mapped_column(BigInteger)  # 逻辑引用 credential
    egress_purpose: Mapped[str] = mapped_column(String(64), default="DATASOURCE")
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    last_test_at: Mapped[datetime | None] = mapped_column()
    last_test_result: Mapped[str | None] = mapped_column(String(16))  # OK/FAILED
    sync_cursor_json: Mapped[dict | None] = mapped_column(JSON)   # 采集水位 + 降频登记
    revision: Mapped[int] = mapped_column(BigInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
