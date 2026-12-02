"""探针端点（M1-AL-06；07 §2.0/§2.5）。

管理端（管理员，权限码 probe:read/probe:manage）：POST /probes（登记+签发一次性
register_token）、GET /probes（列表）、POST /probes/{id}/revoke（吊销）、
POST /probes/{id}/register-token（重签，EXPIRED→PENDING_REGISTER）。
探针端（探针身份 identity_secret Bearer）：POST /probes/register、/probes/heartbeat、
/probes/reports、/probes/backfill。
Router 只做参数校验与 Service 调用（AGENTS.md 原则 6）；业务全在
core/modules/probe/service.py。错误码：PROBE-1001~1005（contracts/schemas/errors.yaml）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field

from backend.core.modules.probe.service import ProbeService
from backend.shared.security.deps import require_permission

router = APIRouter(prefix="/probes", tags=["probe"])


# ---------------------------------------------------------------- 管理端 ----

class ProbeCreateIn(BaseModel):
    """登记待注册探针（07 §2.5；返回一次性 register_token）。"""

    name: str = Field(max_length=128)
    host_ip: str | None = Field(default=None, max_length=64)
    report_period_s: int = Field(default=60, ge=5, le=86400)
    install_dir: str | None = Field(default=None, max_length=256)
    collect_dir: str | None = Field(default=None, max_length=256)
    collect_items: dict[str, Any] | None = None


@router.post("")
def create_probe(body: ProbeCreateIn, _user: Any = Depends(require_permission("probe:manage"))) -> dict:
    """管理员登记待注册探针，签发一次性 register_token。"""
    return {"data": ProbeService().create_probe(
        body.name, host_ip=body.host_ip, report_period_s=body.report_period_s,
        collect_items=body.collect_items, install_dir=body.install_dir,
        collect_dir=body.collect_dir,
    )}


@router.get("")
def list_probes(_user: Any = Depends(require_permission("probe:read"))) -> dict:
    """探针列表（含 last_heartbeat/status/离线指标）。"""
    rows = ProbeService().list_probes()
    return {"data": rows, "page": 1, "page_size": len(rows), "total": len(rows)}


@router.post("/{probe_id}/revoke")
def revoke_probe(probe_id: int, _user: Any = Depends(require_permission("probe:manage"))) -> dict:
    """吊销探针（凭证同事务置 REVOKED，04 §10）。"""
    ProbeService().revoke(probe_id)
    return {"data": {"probe_id": probe_id, "status": "REVOKED"}}


@router.post("/{probe_id}/register-token")
def resign_register_token(
    probe_id: int, _user: Any = Depends(require_permission("probe:manage")),
) -> dict:
    """重签一次性凭证（EXPIRED→PENDING_REGISTER，旧凭证作废，04 §10）。"""
    return {"data": ProbeService().resign_token(probe_id)}


# ---------------------------------------------------------------- 探针端 ----

class ProbeRegisterIn(BaseModel):
    """注册请求（07 §2.5：register_token + host_info）。"""

    register_token: str = Field(max_length=256)
    host_info: dict[str, Any] | None = None


def _probe_bearer(request: Request) -> str:
    """探针身份提取：Bearer identity_secret。"""
    auth = request.headers.get("Authorization") or ""
    return auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else ""


@router.post("/register")
def probe_register(body: ProbeRegisterIn) -> dict:
    """一次性凭证核验与原子消费 → 下发 identity_secret（PENDING_REGISTER→ACTIVE）。"""
    return {"data": ProbeService().register(
        body.register_token, body.host_info or {},
    )}


class HeartbeatIn(BaseModel):
    """心跳（任务卡口径：probe_id + dropped_count + ts）。"""

    probe_id: int
    dropped_count: int = Field(default=0, ge=0)
    ts: str | None = Field(default=None, max_length=64)
    seq: int | None = None


@router.post("/heartbeat")
def probe_heartbeat(
    body: HeartbeatIn,
    request: Request,
    x_request_id: str | None = Header(default=None, alias="X-Request-Id"),
) -> dict:
    """心跳：身份校验→偏差超限 423 PROBE-1003→迟滞恢复计数。"""
    _ = x_request_id
    return {"data": ProbeService().heartbeat(
        body.probe_id, _probe_bearer(request),
        dropped_count=body.dropped_count, ts=body.ts, seq=body.seq,
    )}


class ReportItemIn(BaseModel):
    """单条上报（07 §2.5：seq + captured_at + kind + payload）。"""

    seq: int
    kind: str = Field(default="HEARTBEAT", max_length=16)
    captured_at: str | None = Field(default=None, max_length=64)
    payload: dict[str, Any] | None = None


class ReportsIn(BaseModel):
    probe_id: int
    items: list[ReportItemIn]


@router.post("/reports")
def probe_reports(body: ReportsIn, request: Request) -> dict:
    """实时上报：(probe_id, seq) 去重；ALERT/RECOVERY 转标准告警（进程内）。"""
    result = ProbeService().submit_reports(
        body.probe_id, _probe_bearer(request),
        [i.model_dump() for i in body.items],
    )
    return {"data": result}


class BackfillIn(ReportsIn):
    batch_no: str | None = Field(default=None, max_length=64)


@router.post("/backfill")
def probe_backfill(body: BackfillIn, request: Request) -> dict:
    """补传：seq 升序校验 + 同 reports 去重；per-item verdict FIRST/DUPLICATE。"""
    result = ProbeService().submit_reports(
        body.probe_id, _probe_bearer(request),
        [i.model_dump() for i in body.items],
        backfill=True, batch_no=body.batch_no,
    )
    return {"data": result}
