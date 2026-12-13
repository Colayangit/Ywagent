"""诊断分析 REST 端点（M1-DG-06；07 §2.0/§3）——Router 只做参数校验与 Service 调用。

- GET /api/v1/incidents/{incident_id}/analyses     分析列表（含复用链）
- GET /api/v1/analyses/{run_id}                    分析详情
- GET /api/v1/analyses/{run_id}/evidence           证据清单
- GET /api/v1/analyses/{run_id}/factcard           事实卡 DTO（后端直接渲染）
- POST /api/v1/analyses/{run_id}/replays           historical 回放（差异）

权限码：diagnosis:read（shared/security/permissions.py 已登记）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.diagnosis.service import DiagnosisService
from backend.core.modules.incident.service import IncidentService
from backend.shared.common.errors import ApiError
from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(tags=["diagnosis"])

_svc = DiagnosisService()
_incidents = IncidentService()


def _asset_scope(session: object, user: AuthContext) -> list[int] | None:
    """当前用户显式 ASSET 授权集合；仅通配返回 None。"""
    return AuthorizationService.explicit_resource_scope(session, user.user_id, "ASSET")


def _run_incident_id(session: object, run_id: int) -> int:
    """分析运行 → 所属事件（越权判权前先定位）。"""
    iid = session.execute(  # type: ignore[attr-defined]
        text("SELECT incident_id FROM public.analysis_run WHERE run_id = :rid"),
        {"rid": int(run_id)},
    ).scalar()
    if iid is None:
        raise ApiError("DG-1001", details={"run_id": run_id})
    return int(iid)


@router.get("/incidents/{incident_id}/analyses")
def list_analyses(incident_id: int,
                  user: AuthContext = Depends(require_permission("diagnosis:read"))) -> dict:
    """事件分析列表（含复用链 reused_of_run_id / superseded_by_run_id）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        _incidents.assert_incident_in_scope(session, incident_id, _asset_scope(session, user))
        return {"items": _svc.list_incident_runs(session, incident_id)}

    return {"data": _run()}


@router.get("/analyses/{run_id}")
def get_analysis(run_id: int,
                 user: AuthContext = Depends(require_permission("diagnosis:read"))) -> dict:
    """分析详情。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        _incidents.assert_incident_in_scope(
            session, _run_incident_id(session, run_id), _asset_scope(session, user))
        return _svc.get_run(session, run_id)

    return {"data": _run()}


@router.get("/analyses/{run_id}/evidence")
def list_evidence(run_id: int,
                  user: AuthContext = Depends(require_permission("diagnosis:read"))) -> dict:
    """证据清单（content_json 摘要；大对象给 blob_key）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        _incidents.assert_incident_in_scope(
            session, _run_incident_id(session, run_id), _asset_scope(session, user))
        return {"items": _svc.list_evidence(session, run_id)}

    return {"data": _run()}


@router.get("/analyses/{run_id}/factcard")
def get_fact_card(run_id: int,
                  user: AuthContext = Depends(require_permission("diagnosis:read"))) -> dict:
    """事实卡 DTO（07 §3：故障时间/对象标识/根因状态/影响/指标数值/处置记录）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        _incidents.assert_incident_in_scope(
            session, _run_incident_id(session, run_id), _asset_scope(session, user))
        return _svc.build_fact_card(session, run_id)

    return _run()


class ReplayBody(BaseModel):
    start: str | None = None
    end: str | None = None


@router.post("/analyses/{run_id}/replays")
def replay_analysis(run_id: int, payload: ReplayBody,
                    user: AuthContext = Depends(require_permission("diagnosis:read"))) -> dict:
    """historical 回放：仅用已存证据重跑 evaluator，返回与原结论差异（02 §6.4）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        session = current_session()
        _incidents.assert_incident_in_scope(
            session, _run_incident_id(session, run_id), _asset_scope(session, user))
        new_window = None
        if payload.start and payload.end:
            new_window = {"start": payload.start, "end": payload.end}
        return _svc.replay_historical(session, run_id, new_window)

    return {"data": _run()}
