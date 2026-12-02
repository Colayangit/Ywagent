"""规则域 REST 端点（M1-RU；03 §4、07 §2.0）——Router 只做参数校验与 Service 调用。

端点（任务卡 RU-03）：
- POST /api/v1/rules/drafts                     保存草稿（返回 validation_issues + 版本）
- POST /api/v1/rules/{rule_version_id}/publish  发布（严格校验 + DAG）
- POST /api/v1/rules/{rule_version_id}/disable  停用（CAS）
- POST /api/v1/rules/{rule_version_id}/enable   重新启用（CAS）
- POST /api/v1/rules/{id}/replays               回放（YAML 回放：单规则单窗口）
- POST /api/v1/rules/import-yaml                YAML 导入草稿（RU-05）
- GET  /api/v1/rules/{rule_version_id}          读回草稿/版本（透传 x_extensions）

权限码：rule:read / rule:draft / rule:publish（shared/security/permissions.py 已登记）。
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.core.modules.rule_mgmt.service import RuleService
from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/rules", tags=["rule"])

_svc = RuleService()


class DraftBody(BaseModel):
    body: dict
    rule_deps: list[str] | None = None  # 规则间依赖（规则编码），DAG 发布期检测


class PublishBody(BaseModel):
    expected_revision: int


class DisableBody(BaseModel):
    expected_revision: int


class ReplayBody(BaseModel):
    start: str
    end: str
    asset_id: int | None = None


class ImportYamlBody(BaseModel):
    yaml: str


def _parse_ts(value: str, field: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        from backend.shared.common.errors import ApiError

        raise ApiError("COMMON-0422", details={"field": field, "reason": "bad_iso8601"}) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


@router.post("/drafts")
def save_draft(payload: DraftBody,
               user: AuthContext = Depends(require_permission("rule:draft"))) -> dict:
    """保存草稿（宽松校验；违规返回 validation_issues，不阻断保存）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.save_draft(current_session(), payload.body, user=user.username,
                               rule_deps=payload.rule_deps)

    return {"data": _run()}


@router.post("/import-yaml")
def import_yaml(payload: ImportYamlBody,
                user: AuthContext = Depends(require_permission("rule:draft"))) -> dict:
    """YAML 导入草稿（RU-05）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.import_yaml(current_session(), payload.yaml, user=user.username)

    return {"data": _run()}


@router.post("/{rule_version_id}/publish")
def publish(rule_version_id: int, payload: PublishBody,
            user: AuthContext = Depends(require_permission("rule:publish"))) -> dict:
    """发布（DRAFT → PUBLISHED；严格校验 + 语义 + DAG 循环检测）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.publish(current_session(), rule_version_id,
                            user=user.username, expected_revision=payload.expected_revision)

    return {"data": _run()}


@router.post("/{rule_version_id}/disable")
def disable(rule_version_id: int, payload: DisableBody,
            user: AuthContext = Depends(require_permission("rule:publish"))) -> dict:
    """停用（PUBLISHED → DISABLED，CAS）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.disable(current_session(), rule_version_id,
                            user=user.username, expected_revision=payload.expected_revision)

    return {"data": _run()}


@router.post("/{rule_version_id}/enable")
def enable(rule_version_id: int, payload: DisableBody,
           user: AuthContext = Depends(require_permission("rule:publish"))) -> dict:
    """重新启用（DISABLED → PUBLISHED，CAS）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.disable(current_session(), rule_version_id,
                            user=user.username, expected_revision=payload.expected_revision,
                            enable=True)

    return {"data": _run()}


@router.post("/{rule_version_id}/replays", status_code=200)
def replay(rule_version_id: int, payload: ReplayBody,
           user: AuthContext = Depends(require_permission("rule:read"))) -> dict:
    """回放（M1 简版：对指定时间窗证据重跑 evaluate，返回与基线差异）。"""
    start, end = _parse_ts(payload.start, "start"), _parse_ts(payload.end, "end")

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc.replay(current_session(), rule_version_id,
                           start=start, end=end, asset_id=payload.asset_id)

    return {"data": _run()}


@router.get("/{rule_version_id}")
def get_rule_version(rule_version_id: int,
                     user: AuthContext = Depends(require_permission("rule:read"))) -> dict:
    """读回版本（草稿 x_extensions 原样透传，07 §7 验收链第 2 条）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session
        from backend.core.modules.rule_mgmt.models import RuleVersion

        rv = current_session().get(RuleVersion, rule_version_id)
        if rv is None:
            from backend.shared.common.errors import ApiError

            raise ApiError("COMMON-0404", details={"rule_version_id": rule_version_id})
        return {
            "rule_version_id": rv.rule_version_id, "code": rv.code,
            "version": rv.version, "status": rv.status,
            "body": rv.body_json, "revision": rv.revision,
        }

    return {"data": _run()}
