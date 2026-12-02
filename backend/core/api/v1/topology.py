"""topology 端点（M1-AS-02/03；07 §2.2，任务卡口径）。

- POST /topology/import-yaml：YAML 导入（显式 publish 参数，false=只构建到 READY，
  true=构建+发布，同事务激活）。
- GET /topology/active：active_build_id 与统计。
权限：topology:read / topology:publish（backend/shared/security/permissions.py）。
Router 只做参数校验与 Service 调用（AGENTS.md 原则 6）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.core.modules.topology.service import TopologyService
from backend.shared.security.deps import require_permission

router = APIRouter(prefix="/topology", tags=["topology"])


class ImportYamlIn(BaseModel):
    """YAML 导入请求（assets + relations；publish 显式发布开关）。"""

    yaml: str
    publish: bool = False


@router.post("/import-yaml")
def import_yaml(
    body: ImportYamlIn,
    user: Any = Depends(require_permission("topology:publish")),
) -> dict:
    """导入资产与 DEPENDS_ON 等关系 → 构建 → 校验 →（可选）发布激活。"""
    result = TopologyService().import_assets_yaml(
        body.yaml, publish=body.publish,
        operator=getattr(user, "username", None) or "operator",
    )
    return {"data": result}


@router.get("/active")
def active_topology(
    _user: Any = Depends(require_permission("topology:read")),
) -> dict:
    """当前活动图谱版本指针（active_build_id + 统计）。"""
    return {"data": TopologyService().active_topology()}
