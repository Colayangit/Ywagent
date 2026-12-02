"""知识域 REST 端点（M2-KN-02/03/04；07 §2）——Router 只做参数校验与 Service 调用。

- POST   /api/v1/knowledge/documents            multipart 上传（原件入 MinIO + 建版本 UPLOADED → q.document）
- GET    /api/v1/knowledge/documents            列表 + 状态
- POST   /api/v1/knowledge/documents/{id}/reprocess   失败/等待配置重试（重新入队）
- POST   /api/v1/knowledge/documents/{id}/deprecate   下架（版本 DEPRECATED + outbox VECTOR_PURGE）
- POST   /api/v1/knowledge/search               三通道检索（knowledge:read）
权限码：knowledge:manage / knowledge:read（shared/security/permissions.py 已登记）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field

from backend.shared.persistence.base import transactional
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

_SVC_PROXY = None


def _svc():
    global _SVC_PROXY
    if _SVC_PROXY is None:
        from backend.core.modules.knowledge.service import KnowledgeService

        _SVC_PROXY = KnowledgeService()
    return _SVC_PROXY


class SearchIn(BaseModel):
    """检索请求体（07 §2）。"""

    knowledge_set_ids: list[int] = Field(min_length=1)
    query: str = Field(min_length=1, max_length=2048)
    top_k: int = Field(default=8, ge=1, le=50)


class DeprecateIn(BaseModel):
    """下架请求体。"""

    reason: str = Field(default="DELISTED", max_length=32)


@router.post("/documents")
def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    owner_org: str | None = Form(default=None),
    knowledge_set_ids: str = Form(default=""),   # 逗号分隔
    user: AuthContext = Depends(require_permission("knowledge:manage")),
) -> dict:
    """multipart 上传：文件入 MinIO 原件桶 + 建 UPLOADED 版本 → q.document 管道。"""
    data = file.file.read()
    if not data:
        from backend.shared.common.errors import ApiError

        raise ApiError("COMMON-0422", details={"field": "file", "reason": "empty file"})
    ks_ids = [int(x) for x in knowledge_set_ids.split(",") if x.strip().isdigit()]

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc().upload_document(
            current_session(), filename=file.filename or "upload.md", data=data,
            title=title, owner_org=owner_org, knowledge_set_ids=ks_ids,
            created_by=user.username or "api",
        )

    return {"data": _run()}


@router.get("/documents")
def list_documents(
    status: str | None = Query(default=None, max_length=24),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    user: AuthContext = Depends(require_permission("knowledge:manage")),
) -> dict:
    """文档列表 + 管道状态（04 §8 状态机可视）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc().list_documents(
            current_session(), status=status, page=page, page_size=page_size)

    data = _run()
    return {"data": data["items"], "page": data["page"],
            "page_size": data["page_size"], "total": data["total"]}


@router.post("/documents/{doc_id}/reprocess")
def reprocess_document(
    doc_id: int,
    user: AuthContext = Depends(require_permission("knowledge:manage")),
) -> dict:
    """失败/等待配置（KN-1001 停 INDEXING）重试：重新入队从 process_step 续跑。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc().reprocess(current_session(), doc_id,
                                     created_by=user.username or "api")

    return {"data": _run()}


@router.post("/documents/{doc_id}/deprecate")
def deprecate_document(
    doc_id: int,
    body: DeprecateIn | None = None,
    user: AuthContext = Depends(require_permission("knowledge:manage")),
) -> dict:
    """下架：事务内版本 DEPRECATED + outbox(VECTOR_PURGE)；成员表不动。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc().deprecate_document(
            current_session(), doc_id,
            reason=body.reason if body else "DELISTED",
            created_by=user.username or "api")

    return {"data": _run()}


@router.post("/search")
def search_knowledge(
    body: SearchIn,
    user: AuthContext = Depends(require_permission("knowledge:read")),
) -> dict:
    """三通道检索（权限裁剪前置：仅成员集内活动版本；授权在 auth 层）。"""

    @transactional()
    def _run() -> dict:
        from backend.shared.persistence.base import current_session

        return _svc().search(
            current_session(), user.user_id, body.knowledge_set_ids, body.query, body.top_k)

    return {"data": _run()}


@router.get("/attachments/{attachment_id}")
def download_attachment(
    attachment_id: int,
    user: AuthContext = Depends(require_permission("knowledge:read")),
) -> Response:
    @transactional()
    def _run() -> bytes:
        from backend.shared.persistence.base import current_session

        return _svc().read_attachment(current_session(), user.user_id, attachment_id)

    return Response(
        _run(), media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="attachment-{attachment_id}"',
                 "Cache-Control": "private, no-store"},
    )
