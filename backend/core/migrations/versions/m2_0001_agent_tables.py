"""M2-AG-02 agent 王国自有表迁移（06 §12.9~12.13，文件名前缀 agent_ 归属标识）。

- agent_run（A 档，06 §12.11）：run 运行主表，status 04 §11
  RUNNING/SUCCEEDED/FAILED/CANCELED/INTERRUPTED；lease_owner/lease_until/
  heartbeat_at 供 beat `agent_run.lease_recover` 失租迁移；sse_last_seq 记
  SSE 已分配序号；request_id 透传链路追踪。
- agent_node_run（06 §12.12）：节点执行记录，ix(run_id)。
- tool_invocation（06 §12.13 + M2 任务卡口径）：contract_method 记契约方法名、
  required_permissions_json 记授权快照、request/response_json 只存摘要
  （≤200 字符截断由调用方保证），ix(run_id)、ix(tool_name, started_at)。
- candidate_set（06 §12.10，B 档）：候选快照独立表；resolved_index 用 CAS
  （WHERE resolved_index IS NULL）写入，过期惰性判定不建 beat。
- session_state 复用评估：m0_0001 已建基础表（session_id/public_id/user_id/
  capability/state_json/state_revision/expires_at），本迁移仅 ALTER 补齐
  M2 所需列（06 §12.9）：mode、state_schema_version、dynamic_state_json、
  pending_action_json、summary_blocks_json、last_active_at、locked_by/
  lock_until、conversation_id(UX)。原列名 state_json/state_revision 保留
  兼容（不重命名，避免破坏既有 message 外键与存量读写）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m2_0001_agent_tables"
down_revision = "m1_0008_asset_release"
branch_labels = None
depends_on = None

_AUDIT_COLS = [
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
]


def upgrade() -> None:
    # ── session_state 复用：ALTER 补齐 M2 列（06 §12.9）─────────────────
    op.add_column("session_state", sa.Column("conversation_id", sa.BigInteger))
    op.add_column("session_state", sa.Column("mode", sa.String(16)))
    op.add_column("session_state", sa.Column("state_schema_version", sa.Integer, nullable=False, server_default="1"))
    op.add_column("session_state", sa.Column("dynamic_state_json", sa.JSON))
    op.add_column("session_state", sa.Column("pending_action_json", sa.JSON))
    op.add_column("session_state", sa.Column("summary_blocks_json", sa.JSON))
    op.add_column("session_state", sa.Column("last_active_at", sa.DateTime(timezone=True)))
    op.add_column("session_state", sa.Column("locked_by", sa.String(128)))
    op.add_column("session_state", sa.Column("lock_until", sa.DateTime(timezone=True)))
    # 普通唯一（conversation_id 可空；两库多 NULL 不阻挡）——06 §12.9 UX
    op.create_unique_constraint("ux_session_state_conversation", "session_state", ["conversation_id"])

    # ── 06 §12.11 agent_run（A 档）──────────────────────────────────────
    op.create_table(
        "agent_run",
        sa.Column("run_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32)),                       # RN 前缀
        sa.Column("session_id", sa.BigInteger),
        sa.Column("conversation_id", sa.BigInteger),
        sa.Column("message_id", sa.BigInteger),
        sa.Column("release_record_id", sa.BigInteger),
        sa.Column("capability", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="RUNNING"),
        sa.Column("perm_version", sa.BigInteger, nullable=False, server_default="1"),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("sse_last_seq", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("cancel_reason", sa.String(32)),                # USER/PERMISSION_REVOKED/TIMEOUT
        sa.Column("request_id", sa.String(64)),
        sa.Column("error_json", sa.JSON),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_agent_run_public_id"),
        sa.UniqueConstraint("biz_no", name="ux_agent_run_biz_no"),
        sa.ForeignKeyConstraint(["session_id"], ["session_state.session_id"],
                                name="fk_agent_run_session"),
    )
    op.create_index("ix_agent_run_status_lease", "agent_run", ["status", "lease_until"])
    op.create_index("ix_agent_run_conversation", "agent_run", ["conversation_id"])

    # ── 06 §12.12 agent_node_run ───────────────────────────────────────
    op.create_table(
        "agent_node_run",
        sa.Column("node_run_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.BigInteger, nullable=False),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("node_version", sa.String(32)),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False, server_default="RUNNING"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer),
        sa.Column("input_digest", sa.String(64)),
        sa.Column("output_summary_json", sa.JSON),
        sa.Column("error_json", sa.JSON),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["run_id"], ["agent_run.run_id"], name="fk_node_run_run"),
    )
    op.create_index("ix_agent_node_run_run", "agent_node_run", ["run_id"])

    # ── 06 §12.13 tool_invocation（审计表，只存摘要）───────────────────
    op.create_table(
        "tool_invocation",
        sa.Column("invocation_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.BigInteger, nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.Column("tool_version", sa.String(32)),
        sa.Column("contract_method", sa.String(128)),
        sa.Column("required_permissions_json", sa.JSON),
        sa.Column("args_digest", sa.String(64)),
        sa.Column("status", sa.String(16), nullable=False, server_default="RUNNING"),
        sa.Column("timeout_s", sa.Integer),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("request_json", sa.JSON),                       # 摘要（≤200 截断由调用方保证）
        sa.Column("response_json", sa.JSON),                      # 摘要（≤200 截断由调用方保证）
        sa.Column("summary_text", sa.String(200)),                # 授权摘要
        sa.Column("error_code", sa.String(32)),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        *_AUDIT_COLS,
        sa.ForeignKeyConstraint(["run_id"], ["agent_run.run_id"], name="fk_tool_invocation_run"),
    )
    op.create_index("ix_tool_invocation_run", "tool_invocation", ["run_id"])
    op.create_index("ix_tool_invocation_tool_started", "tool_invocation", ["tool_name", "started_at"])

    # ── 06 §12.10 candidate_set（B 档，候选快照）───────────────────────
    op.create_table(
        "candidate_set",
        sa.Column("cs_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("public_id", sa.String(26), nullable=False),
        sa.Column("biz_no", sa.String(32)),                       # CS 前缀
        sa.Column("session_id", sa.BigInteger),
        sa.Column("source_run_id", sa.BigInteger),
        sa.Column("kind", sa.String(32), nullable=False),         # SELECT_INCIDENT/SELECT_ASSET/CONFIRM
        sa.Column("options_json", sa.JSON, nullable=False),       # 不可变
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_index", sa.Integer),                  # CAS：WHERE resolved_index IS NULL
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_run_id", sa.BigInteger),
        sa.Column("revision", sa.BigInteger, nullable=False, server_default="1"),
        *_AUDIT_COLS,
        sa.UniqueConstraint("public_id", name="ux_candidate_set_public_id"),
        sa.UniqueConstraint("biz_no", name="ux_candidate_set_biz_no"),
        sa.ForeignKeyConstraint(["session_id"], ["session_state.session_id"],
                                name="fk_candidate_set_session"),
    )


def downgrade() -> None:
    op.drop_table("candidate_set")
    op.drop_index("ix_tool_invocation_tool_started", table_name="tool_invocation")
    op.drop_index("ix_tool_invocation_run", table_name="tool_invocation")
    op.drop_table("tool_invocation")
    op.drop_index("ix_agent_node_run_run", table_name="agent_node_run")
    op.drop_table("agent_node_run")
    op.drop_index("ix_agent_run_conversation", table_name="agent_run")
    op.drop_index("ix_agent_run_status_lease", table_name="agent_run")
    op.drop_table("agent_run")
    op.drop_constraint("ux_session_state_conversation", "session_state", type_="unique")
    for col in ("conversation_id", "mode", "state_schema_version", "dynamic_state_json",
                "pending_action_json", "summary_blocks_json", "last_active_at",
                "locked_by", "lock_until"):
        op.drop_column("session_state", col)
