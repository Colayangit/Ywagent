"""M1-DG-01 诊断域迁移：analysis_run / evidence（06 §5.3/§5.4、04 §5）。

- analysis_run：三维分离（执行 status / 证据 evidence_completeness /
  结论 status_verdict）；input_fingerprint 七要素 Hash 普通索引；
  active_key 可空激活键（06 §1.1 R1）：RUNNING、SUCCEEDED 或可复用 PARTIAL 时
  = input_fingerprint，FAILED / 不可复用 PARTIAL 同一 UPDATE 置 NULL；
  UX(active_key) 承担复用三分支并发裁决（不建部分唯一索引，金仓兼容）。
- reused_of_run_id（任务卡 DG-02 要求保留）与 superseded_by_run_id（P0-4）：
  同表自引用物理 FK（06 §1：同库成对表）。
- job_id FK job（P0-3）：job 终止/失租回收时同事务把 RUNNING run 置 FAILED
  （DG-07，worker fail 路径同事务实现）。
- evidence：摘要与定位存 content_json；大对象（>8KB 指标序列/大快照）进
  MinIO（bucket ops-artifacts），blob_key 持不可变对象键；
  UX(run_id, evidence_code)（06 §5.4）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m1_0005_diagnostics"
down_revision = "m1_0004_rules"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # 5.3 analysis_run（A 档）
    op.create_table(
        "analysis_run",
        sa.Column("run_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("incident_id", sa.BigInteger, nullable=False),
        sa.Column("rule_version_id", sa.BigInteger, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),                 # UX(incident_id, version)
        sa.Column("trigger", sa.String(32), nullable=False, server_default="MANUAL"),
        # ALERT/LATE_EVIDENCE/MANUAL/REPLAY/API
        sa.Column("status", sa.String(16), nullable=False, server_default="RUNNING"),
        # 【执行维度】RUNNING/SUCCEEDED/PARTIAL/FAILED（04 §5，无 SUPERSEDED）
        sa.Column("partial_reusable", sa.Boolean),                        # 仅 PARTIAL 有值
        sa.Column("unavailable_sources_json", sa.JSON),                   # PARTIAL 失败数据源及原因码
        sa.Column("evidence_completeness", sa.String(16), nullable=False, server_default="COMPLETE"),
        # 【证据维度】COMPLETE/PARTIAL
        sa.Column("status_verdict", sa.String(16)),
        # 【结论维度】CONFIRMED/SUSPECTED/INSUFFICIENT/MANUAL_REQUIRED/NORMAL
        sa.Column("input_fingerprint", sa.String(64), nullable=False),    # 七要素 SHA-256（ix）
        sa.Column("active_key", sa.String(64)),                           # 可空激活键（06 §1.1 R1）
        sa.Column("reused_of_run_id", sa.BigInteger),                     # 任务卡 DG-02：复用来源
        sa.Column("superseded_by_run_id", sa.BigInteger),                 # P0-4 被更高版本回填
        sa.Column("job_id", sa.BigInteger),                               # P0-3：执行本 run 的 job
        sa.Column("metric_window_json", sa.JSON),
        sa.Column("executor_version", sa.String(32), nullable=False, server_default="diag-exec-1.0.0"),
        sa.Column("conditions_json", sa.JSON),                            # 条件树逐条求值明细
        sa.Column("candidates_json", sa.JSON),                            # 候选根因（判定表输出）
        sa.Column("impact_json", sa.JSON),                                # 影响四组
        sa.Column("missing_evidence_json", sa.JSON),                      # 缺失证据登记
        sa.Column("result_json", sa.JSON),                                # 结构化输出（07 §3 事实卡原料+intents）
        sa.Column("error_summary", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_analysis_run_public_id"),
        sa.UniqueConstraint("incident_id", "version", name="ux_analysis_run_incident_version"),
        sa.UniqueConstraint("active_key", name="ux_analysis_run_active_key"),
        sa.ForeignKeyConstraint(["incident_id"], ["public.incident.incident_id"],
                                name="fk_analysis_run_incident"),
        sa.ForeignKeyConstraint(["rule_version_id"], ["public.rule_version.rule_version_id"],
                                name="fk_analysis_run_rule_version"),
        sa.ForeignKeyConstraint(["reused_of_run_id"], ["public.analysis_run.run_id"],
                                name="fk_analysis_run_reused_of", use_alter=True),
        sa.ForeignKeyConstraint(["superseded_by_run_id"], ["public.analysis_run.run_id"],
                                name="fk_analysis_run_superseded", use_alter=True),
        sa.ForeignKeyConstraint(["job_id"], ["public.job.job_id"], name="fk_analysis_run_job"),
        schema="public",
    )
    op.create_index("ix_analysis_run_fingerprint", "analysis_run", ["input_fingerprint"], schema="public")
    op.create_index("ix_analysis_run_incident_status", "analysis_run", ["incident_id", "status"], schema="public")

    # 5.4 evidence（C 档）
    op.create_table(
        "evidence",
        sa.Column("evidence_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.BigInteger, nullable=False),
        sa.Column("evidence_code", sa.String(8), nullable=False),         # E01…（事实卡引用）
        sa.Column("kind", sa.String(16), nullable=False),                 # METRIC/ALERT/TOPOLOGY/RULE/DOC
        sa.Column("blob_key", sa.String(256)),                            # MinIO 不可变对象键（大对象）
        sa.Column("content_json", sa.JSON),                               # 摘要与定位（≤8KB 内联）
        sa.Column("required_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("supporting_flag", sa.Boolean, nullable=False, server_default=sa.text("false")),
        *_AUDIT_COLS,
        sa.UniqueConstraint("run_id", "evidence_code", name="ux_evidence_run_code"),
        sa.ForeignKeyConstraint(["run_id"], ["public.analysis_run.run_id"],
                                name="fk_evidence_run", ondelete="CASCADE"),
        schema="public",
    )
    op.create_index("ix_evidence_run_kind", "evidence", ["run_id", "kind"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_evidence_run_kind", table_name="evidence", schema="public")
    op.drop_table("evidence", schema="public")
    op.drop_index("ix_analysis_run_incident_status", table_name="analysis_run", schema="public")
    op.drop_index("ix_analysis_run_fingerprint", table_name="analysis_run", schema="public")
    op.drop_table("analysis_run", schema="public")
