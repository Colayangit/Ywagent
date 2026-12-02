"""business/datasource：数据源连接器（M1-DS-01；方案 §9/§10.3、02 §11 EgressGuard）。

- CRUD：保存 HTTP 数据源时先 EgressGuard.check_url（默认拒绝回环/私网，
  purpose 允许网段放行）；拒绝 DS-1002，详细原因仅审计不外漏。
- test_connection：HTTP 经 EgressGuard.client GET；非 2xx/异常统一
  "目标不可达或不被允许"（DS-1002），last_test_at/result 登记 + 审计。
- preview：HTTP JSON 取样 ≤20 行 + 脱敏（字段名匹配
  password/token/secret/key 的值打码）；TABLE 连接器 TODO M1-DS-02。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import func, select

from backend.core.modules.audit.service import AuditRecorder
from backend.core.modules.datasource.models import Datasource
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence.base import guarded_update
from backend.shared.security.egress import EgressDenied, EgressGuard

logger = logging.getLogger(__name__)

UNIFIED_DENY_MSG = "目标不可达或不被允许"
PREVIEW_MAX_ROWS = 20
HTTP_TIMEOUT_S = 10.0
SENSITIVE_KEY_RE = re.compile(r"(password|token|secret|key)", re.IGNORECASE)
MASK = "******"


def _guard() -> EgressGuard:
    return EgressGuard()


def mask_row(row: dict[str, Any]) -> dict[str, Any]:
    """脱敏：字段名命中 password/token/secret/key → 值打码。"""
    return {
        k: (MASK if isinstance(v, str) and SENSITIVE_KEY_RE.search(k) else v)
        for k, v in row.items()
    }


def _rows_from_payload(payload: Any, row_path: str | None) -> list[dict]:
    """从 JSON 提取行列表：顶层 list，或按 row_path（点路径）下钻。"""
    data = payload
    if row_path:
        for part in row_path.split("."):
            if isinstance(data, dict):
                data = data.get(part)
            else:
                break
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        data = data["items"]
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict)]


class DataSourceService:
    """数据源域 Service（Router / worker 只经本类）。"""

    # ── CRUD ───────────────────────────────────────────────────────────────
    @staticmethod
    def list_datasources(session: Any, *, page: int = 1, page_size: int = 20) -> dict:
        total = session.execute(
            select(func.count()).select_from(Datasource)
        ).scalar_one()
        rows = session.execute(
            select(Datasource).order_by(Datasource.datasource_id)
            .offset((page - 1) * page_size).limit(page_size)
        ).scalars().all()
        return {"items": rows, "page": page, "page_size": page_size, "total": int(total)}

    @staticmethod
    def get(session: Any, datasource_id: int) -> Datasource:
        ds = session.get(Datasource, int(datasource_id))
        if ds is None:
            raise ApiError("COMMON-0404", details={"datasource_id": datasource_id})
        return ds

    @classmethod
    def create(cls, session: Any, *, name: str, type_: str, params: dict,
               egress_purpose: str = "DATASOURCE", credential_ref: int | None = None,
               created_by: str = "api") -> Datasource:
        if type_ not in ("TABLE", "HTTP"):
            raise ApiError("COMMON-0422", details={"field": "type", "allowed": ["TABLE", "HTTP"]})
        if type_ == "HTTP":
            cls._check_http_params(session, params, egress_purpose, actor=created_by)
        else:
            # TODO M1-DS-02：表连接器（金仓外部库）校验（只读账号 + sqlglot 单条 SELECT）
            pass
        ds = Datasource(
            public_id=new_public_id(), name=name, type=type_, params_json=params,
            credential_ref=credential_ref, egress_purpose=egress_purpose,
            status="ACTIVE", created_by=created_by,
        )
        session.add(ds)
        session.flush()
        AuditRecorder.record(
            session, event_code="DATASOURCE_CREATE",
            object_type="datasource", object_id=str(ds.datasource_id),
            detail={"name": name, "type": type_}, created_by=created_by,
        )
        return ds

    @classmethod
    def update(cls, session: Any, datasource_id: int, *, values: dict,
               expected_revision: int, updated_by: str = "api") -> Datasource:
        ds = cls.get(session, datasource_id)
        if values.get("params_json") is not None and ds.type == "HTTP":
            cls._check_http_params(session, values["params_json"],
                                   values.get("egress_purpose", ds.egress_purpose),
                                   actor=updated_by)
        allowed = {k: v for k, v in values.items() if k in (
            "name", "params_json", "credential_ref", "egress_purpose", "status",
            "sync_cursor_json",
        )}
        guarded_update(session, Datasource, datasource_id, expected_revision, allowed)
        AuditRecorder.record(
            session, event_code="DATASOURCE_UPDATE",
            object_type="datasource", object_id=str(datasource_id),
            detail={"fields": sorted(allowed)}, created_by=updated_by,
        )
        session.flush()
        return cls.get(session, datasource_id)

    @staticmethod
    def delete(session: Any, datasource_id: int, *, deleted_by: str = "api") -> None:
        ds = DataSourceService.get(session, datasource_id)
        AuditRecorder.record(
            session, event_code="DATASOURCE_DELETE",
            object_type="datasource", object_id=str(datasource_id),
            detail={"name": ds.name}, created_by=deleted_by,
        )
        session.delete(ds)
        session.flush()

    # ── 连通性 / 预览 ──────────────────────────────────────────────────────
    @classmethod
    def test_connection(cls, session: Any, datasource_id: int, *, actor: str = "api") -> dict:
        """HTTP 经 EgressGuard.client GET；非 2xx/异常统一 DS-1002 文案，不外泄细节。

        last_test_at/result 登记与审计走 REQUIRES_NEW（结果登记不随失败异常回滚）。
        """
        ds = cls.get(session, datasource_id)
        ok, reason = False, ""
        if ds.type == "HTTP":
            url = str((ds.params_json or {}).get("url", ""))
            try:
                with _guard().client(purpose=ds.egress_purpose, timeout_s=HTTP_TIMEOUT_S) as client:
                    resp = client.get(url)
                ok = 200 <= resp.status_code < 300
                if not ok:
                    reason = f"non-2xx: {resp.status_code}"
            except EgressDenied as exc:
                reason = f"egress denied: {exc.reason}"
            except Exception as exc:  # noqa: BLE001
                reason = f"error: {type(exc).__name__}"
        else:
            # TODO M1-DS-02：TABLE 连接器连通性测试（金仓外部库，只读账号）
            reason = "TABLE connector not implemented (M1-DS-02)"
        cls._persist_test_result(ds.datasource_id, ok, reason, actor=actor)
        if not ok:
            raise ApiError("DS-1002", message=UNIFIED_DENY_MSG)  # 细节只留审计
        return {"datasource_id": datasource_id, "result": "OK"}

    @staticmethod
    def _persist_test_result(datasource_id: int, ok: bool, reason: str, *, actor: str) -> None:
        """测试结果登记（REQUIRES_NEW）：失败异常不回滚登记与审计。"""
        from backend.shared.persistence import transactional as tx

        result = "OK" if ok else "FAILED"

        @tx("REQUIRES_NEW")
        def _run() -> None:
            from backend.shared.persistence.base import current_session

            s = current_session()
            cur = s.get(Datasource, datasource_id)
            guarded_update(s, Datasource, datasource_id, cur.revision, {
                "last_test_at": utcnow(), "last_test_result": result,
            })
            AuditRecorder.record(
                s, event_code="DATASOURCE_TEST",
                object_type="datasource", object_id=str(datasource_id),
                result=result, detail={"reason": reason}, created_by=actor,
            )

        _run()

    @classmethod
    def preview(cls, session: Any, datasource_id: int, *, row_path: str | None = None,
                actor: str = "api") -> dict:
        """HTTP JSON 取样 ≤20 行 + 脱敏；TABLE 连接器 M1-DS-02。"""
        ds = cls.get(session, datasource_id)
        if ds.type != "HTTP":
            raise ApiError("COMMON-0501", details={"resource": "datasource.preview(TABLE)"})
        url = str((ds.params_json or {}).get("url", ""))
        try:
            with _guard().client(purpose=ds.egress_purpose, timeout_s=HTTP_TIMEOUT_S) as client:
                resp = client.get(url)
            if not (200 <= resp.status_code < 300):
                raise RuntimeError(f"non-2xx: {resp.status_code}")
            payload = resp.json()
        except EgressDenied as exc:
            AuditRecorder.record_standalone(
                event_code="DATASOURCE_PREVIEW_DENIED",
                object_type="datasource", object_id=str(datasource_id),
                detail={"reason": exc.reason}, created_by=actor,
            )
            raise ApiError("DS-1002", message=UNIFIED_DENY_MSG) from None
        except Exception as exc:  # noqa: BLE001
            logger.info("datasource preview failed ds=%s: %s", datasource_id, exc)
            raise ApiError("DS-1002", message=UNIFIED_DENY_MSG) from None
        rows = _rows_from_payload(payload, row_path or (ds.params_json or {}).get("row_path"))[:PREVIEW_MAX_ROWS]
        return {
            "datasource_id": datasource_id,
            "columns": sorted({c for r in rows for c in r}),
            "rows": [mask_row(r) for r in rows],
            "row_count": len(rows),
        }

    # ── 内部 ───────────────────────────────────────────────────────────────
    @staticmethod
    def _check_http_params(session: Any, params: dict, purpose: str, *, actor: str) -> None:
        url = str(params.get("url", ""))
        if not url:
            raise ApiError("COMMON-0422", details={"field": "params_json.url"})
        try:
            _guard().check_url(url, purpose=purpose or "DATASOURCE")
        except EgressDenied as exc:
            AuditRecorder.record_standalone(
                event_code="DATASOURCE_EGRESS_DENIED",
                object_type="datasource", detail={"reason": exc.reason},
                created_by=actor,
            )
            raise ApiError("DS-1002", message=UNIFIED_DENY_MSG) from None
