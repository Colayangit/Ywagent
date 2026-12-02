"""诊断域 ORM 模型（映射 m1_0005_diagnostics；06 §5.3/§5.4、04 §5 三维分离）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from backend.shared.common.timeutil import utcnow

EXECUTOR_VERSION = "diag-exec-1.0.0"

# 执行维度（04 §5：无 SUPERSEDED，被取代用 superseded_by_run_id 标注）
ST_RUNNING = "RUNNING"
ST_SUCCEEDED = "SUCCEEDED"
ST_PARTIAL = "PARTIAL"
ST_FAILED = "FAILED"

# 结论维度（02 §5.3 判定表输出；CONFIRMED 只由人工复核写入，引擎不产出）
VD_CONFIRMED = "CONFIRMED"
VD_SUSPECTED = "SUSPECTED"
VD_INSUFFICIENT = "INSUFFICIENT"
VD_MANUAL_REQUIRED = "MANUAL_REQUIRED"
VD_NORMAL = "NORMAL"

# 证据维度
EC_COMPLETE = "COMPLETE"
EC_PARTIAL = "PARTIAL"


class DiagnosisBase(DeclarativeBase):
    pass


class AnalysisRun(DiagnosisBase):
    """analysis_run（06 §5.3；active_key 可空激活键承担复用三分支裁决）。"""

    __tablename__ = "analysis_run"

    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(26), unique=True)
    incident_id: Mapped[int] = mapped_column(BigInteger)
    rule_version_id: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(16), default="MANUAL")
    # 执行维度
    status: Mapped[str] = mapped_column(String(16), default=ST_RUNNING)
    partial_reusable: Mapped[bool | None] = mapped_column(Boolean)
    unavailable_sources_json: Mapped[list | None] = mapped_column(JSON)
    # 证据维度
    evidence_completeness: Mapped[str] = mapped_column(String(16), default=EC_COMPLETE)
    # 结论维度
    status_verdict: Mapped[str | None] = mapped_column(String(16))
    input_fingerprint: Mapped[str] = mapped_column(String(64))
    active_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    reused_of_run_id: Mapped[int | None] = mapped_column(BigInteger)
    superseded_by_run_id: Mapped[int | None] = mapped_column(BigInteger)
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    metric_window_json: Mapped[dict | None] = mapped_column(JSON)
    executor_version: Mapped[str] = mapped_column(String(32), default=EXECUTOR_VERSION)
    conditions_json: Mapped[list | None] = mapped_column(JSON)
    candidates_json: Mapped[list | None] = mapped_column(JSON)
    impact_json: Mapped[dict | None] = mapped_column(JSON)
    missing_evidence_json: Mapped[list | None] = mapped_column(JSON)
    result_json: Mapped[dict | None] = mapped_column(JSON)
    error_summary: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")


class Evidence(DiagnosisBase):
    """evidence（06 §5.4；大对象 blob_key 进 MinIO，bucket ops-artifacts）。"""

    __tablename__ = "evidence"

    evidence_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(BigInteger)
    evidence_code: Mapped[str] = mapped_column(String(8))       # E01…
    kind: Mapped[str] = mapped_column(String(16))               # METRIC/ALERT/TOPOLOGY/RULE/DOC
    blob_key: Mapped[str | None] = mapped_column(String(256))
    content_json: Mapped[dict | None] = mapped_column(JSON)
    required_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    supporting_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str] = mapped_column(default="system")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str] = mapped_column(default="system")
