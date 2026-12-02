"""business/knowledge：知识文档上传/重试/列表/三类失效（M2-KN-02/03/04）。

- 管道：upload 建 knowledge_document + document_version(UPLOADED) 并经
  TaskEngine.submit("document.process") 入 q.document（事务内写 job，提交后投递）；
  失败/等待配置经 reprocess 重新入队（从 process_step 续跑）。
- 三类失效分离（v1.3 用例 1 语义，02 §4.3 / 04 §8 / 03 §6.3.1）：
  1) deprecate_document：版本 DEPRECATED + chunk PURGE_PENDING + outbox(VECTOR_PURGE)
     —— 向量删除异步，提交即不可检索；
  2) remove_from_set：只改 knowledge_set_member → REMOVED（文档/向量/状态机不动）；
  3) revoke_grant：走 authorization 模块既有实现（本模块不动授权）。
  检索实时按成员表过滤（授权在 auth 层）。
- MinIO 为平台内网存储（ArtifactStore，不经 EgressGuard，见 infrastructure/minio）。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select, text

from backend.core.modules.audit.service import record  # 跨模块唯一合法路径（importlinter 已登记）
from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.knowledge.pipeline import (
    ERR_DOC_NOT_FOUND,
    ERR_DOC_STATE,
    doc_type_for,
    upload_payload_hash,
)
from backend.core.modules.knowledge.search import KnowledgeSearchService as KnowledgeSearchService
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow

logger = logging.getLogger(__name__)

QUEUE_DOCUMENT = "q.document"

_ORIGINAL_BUCKET = "ops-originals"   # 原件桶（06 §8.2 minio_key；对象键 f"knowledge/{public_id}/{version}"）


class KnowledgeService:
    """知识域应用服务（Router 只做参数校验与本服务调用）。"""

    @staticmethod
    def index_snapshot(session: Any, after_id: int, limit: int = 200) -> list:
        return session.execute(text(
            "SELECT v.doc_version_id, v.revision, v.embedding_collection, count(c.chunk_id) AS expected "
            "FROM document_version v LEFT JOIN chunk c ON c.document_version_id = v.doc_version_id "
            "AND c.vector_state = 'DONE' WHERE v.doc_version_id > :after_id "
            "AND v.status = 'PUBLISHED' AND v.active_document_id IS NOT NULL "
            "AND v.embedding_collection IS NOT NULL "
            "GROUP BY v.doc_version_id, v.revision, v.embedding_collection "
            "ORDER BY v.doc_version_id LIMIT :limit"
        ), {"after_id": after_id, "limit": limit}).all()

    @staticmethod
    def queue_index_rebuild(session: Any, version_id: int, revision: int, collection: str) -> bool:
        from backend.core.engines.task.engine import TaskEngine

        updated = session.execute(text(
            "UPDATE document_version SET status = 'INDEX_STALE', process_step = 'INDEX', "
            "index_vector_ok = FALSE, revision = revision + 1, updated_at = now(), "
            "updated_by = 'document.index_consistency' "
            "WHERE doc_version_id = :id AND revision = :revision AND status = 'PUBLISHED' "
            "AND active_document_id IS NOT NULL"
        ), {"id": version_id, "revision": revision})
        if updated.rowcount != 1:
            return False
        TaskEngine(session).submit(
            "document.process", business_key=f"knowledge:{version_id}",
            payload={"doc_version_id": version_id, "rebuild_collection": collection},
            idempotency_key=f"document.process:{version_id}",
            queue=QUEUE_DOCUMENT, session=session,
        )
        record(session, event_code="knowledge_index_stale", subject_type="SYSTEM",
               subject_id="document.index_consistency", object_type="document_version",
               object_id=str(version_id), result="SUCCESS", detail={"collection": collection})
        return True

    def search(self, session: Any, user_id: int, knowledge_set_ids: list[int],
               query: str, top_k: int) -> dict:
        allowed = AuthorizationService.granted_resource_ids(
            session, user_id, "KNOWLEDGE_SET", knowledge_set_ids)
        return KnowledgeSearchService().search(session, allowed, query, top_k=top_k)

    def read_attachment(self, session: Any, user_id: int, attachment_id: int) -> bytes:
        """按活动文档版本和当前知识集授权读取原件。"""
        from backend.core.infrastructure.minio import ArtifactStore
        from backend.core.modules.knowledge.models import (
            DocumentVersion,
            KnowledgeDocument,
            KnowledgeSetMember,
        )

        version = session.scalar(
            select(DocumentVersion)
            .join(KnowledgeDocument, KnowledgeDocument.doc_id == DocumentVersion.document_id)
            .where(DocumentVersion.doc_version_id == attachment_id,
                   DocumentVersion.status == "PUBLISHED",
                   DocumentVersion.active_document_id.is_not(None),
                   KnowledgeDocument.status == "ACTIVE")
        )
        if version is None or not version.minio_key:
            raise ApiError(ERR_DOC_NOT_FOUND)

        memberships = session.scalars(select(KnowledgeSetMember.ks_id).where(
            KnowledgeSetMember.document_version_id == attachment_id,
            KnowledgeSetMember.status == "ACTIVE",
        )).all()
        if not AuthorizationService.granted_resource_ids(
            session, user_id, "KNOWLEDGE_SET", memberships
        ):
            raise ApiError("AUTH-1403")

        try:
            return ArtifactStore().get_bytes(version.minio_key)
        except Exception as exc:
            logger.warning("Unable to read knowledge attachment %s", attachment_id, exc_info=True)
            raise ApiError("COMMON-0503") from exc

    # ---- 上传（M2-KN-02）----------------------------------------------------
    def upload_document(
        self, session: Any, *, filename: str, data: bytes,
        title: str | None = None, owner_org: str | None = None,
        knowledge_set_ids: list[int] | None = None, created_by: str = "api",
    ) -> dict:
        """文件入 MinIO 原件桶 → 建 knowledge_document + document_version(UPLOADED)
        →（事务内）TaskEngine.submit document.process。返回文档/版本标识。"""
        from backend.core.engines.task.engine import TaskEngine
        from backend.core.modules.knowledge.models import (
            DocumentVersion,
            KnowledgeDocument,
            KnowledgeSetMember,
        )

        doc_type = doc_type_for(filename)
        title = title or filename.rsplit(".", 1)[0]
        doc = KnowledgeDocument(
            public_id=new_public_id(), title=title, doc_type=doc_type,
            source="UPLOAD", owner_org=owner_org, created_by=created_by,
            updated_by=created_by,
        )
        session.add(doc)
        session.flush()
        version = DocumentVersion(
            public_id=new_public_id(), document_id=doc.doc_id, version=1,
            minio_key=f"knowledge/{doc.public_id}/v1", file_hash=upload_payload_hash(data),
            status="UPLOADED", created_by=created_by, updated_by=created_by,
        )
        session.add(version)
        session.flush()
        for ks_id in knowledge_set_ids or []:
            session.add(KnowledgeSetMember(
                ks_id=ks_id, document_version_id=version.doc_version_id,
                created_by=created_by, updated_by=created_by,
            ))
        # 原件入 MinIO（内网对象存储写；失败抛 KN-1004 语义由调用方回滚）
        _put_original(version.minio_key, data, content_type=_content_type(doc_type))
        doc.current_version_id = None  # 未发布前无活动版本（⇒ 文档 DISABLED 口径）
        # 任务入队（事务内写 job，提交后投递；02 §9.1）
        TaskEngine(session).submit(
            "document.process",
            business_key=f"knowledge:{version.doc_version_id}",
            payload={"doc_version_id": version.doc_version_id},
            idempotency_key=f"document.process:{version.doc_version_id}",
            queue=QUEUE_DOCUMENT,
            session=session,
        )
        return {
            "doc_id": doc.doc_id, "doc_public_id": doc.public_id,
            "doc_version_id": version.doc_version_id,
            "version_public_id": version.public_id, "status": version.status,
        }

    # ---- 重试（从 process_step 续跑；04 §8 FAILED/MANUAL_REVIEW → PROCESSING）--
    def reprocess(self, session: Any, doc_id: int, *, created_by: str = "api") -> dict:
        from backend.core.engines.task.engine import TaskEngine
        from backend.core.modules.knowledge.models import DocumentVersion

        version = session.execute(
            select(DocumentVersion).where(DocumentVersion.document_id == doc_id)
            .order_by(DocumentVersion.version.desc()).limit(1)
        ).scalar_one_or_none()
        if version is None:
            raise ApiError(ERR_DOC_NOT_FOUND, details={"doc_id": doc_id})
        if version.status not in ("FAILED", "MANUAL_REVIEW", "INDEXING"):
            raise ApiError(ERR_DOC_STATE, details={
                "doc_id": doc_id, "status": version.status})
        payload = {"doc_version_id": version.doc_version_id}
        if version.active_document_id is not None and version.embedding_collection:
            payload["rebuild_collection"] = version.embedding_collection
        TaskEngine(session).submit(
            "document.process",
            business_key=f"knowledge:{version.doc_version_id}",
            payload=payload,
            idempotency_key=f"document.process:{version.doc_version_id}",
            queue=QUEUE_DOCUMENT,
            session=session,
        )
        return {"doc_version_id": version.doc_version_id, "from_step": version.process_step}

    # ---- 列表（状态查询）-----------------------------------------------------
    def list_documents(
        self, session: Any, *, status: str | None = None, page: int = 1,
        page_size: int = 20,
    ) -> dict:

        cond = ""
        params: dict[str, Any] = {}
        if status:
            cond = "WHERE v.status = :st"
            params["st"] = status
        total = session.execute(
            text(f"SELECT count(*) FROM document_version v {cond}"), params,
        ).scalar_one()
        rows = session.execute(
            text(
                "SELECT d.doc_id, d.public_id, d.title, d.doc_type, d.status AS doc_status, "
                "v.doc_version_id, v.version, v.status AS version_status, "
                "v.process_step, v.error_summary, v.published_at "
                "FROM document_version v JOIN knowledge_document d "
                "ON d.doc_id = v.document_id "
                f"{cond} ORDER BY v.doc_version_id DESC LIMIT :lim OFFSET :off"
            ),
            {**params, "lim": page_size, "off": (page - 1) * page_size},
        ).mappings().all()
        return {"items": [dict(r) for r in rows], "page": page,
                "page_size": page_size, "total": int(total)}

    # ---- 三类失效 1：文档下架（全局；M2-KN-04）--------------------------------
    def deprecate_document(
        self, session: Any, doc_id: int, *, reason: str = "DELISTED",
        created_by: str = "api",
    ) -> dict:
        """版本 DEPRECATED + chunk PURGE_PENDING + outbox(VECTOR_PURGE)（同事务）。

        提交即不可检索（查询按激活键过滤），向量删除异步；knowledge_set_member
        不动（三通道分离规范）。
        """
        from backend.core.engines.task.models import Outbox
        from backend.core.modules.knowledge.models import DocumentVersion

        version = session.execute(
            select(DocumentVersion).where(
                DocumentVersion.document_id == doc_id,
                DocumentVersion.active_document_id.is_not(None),
            ).with_for_update()
        ).scalar_one_or_none()
        if version is None:
            # 无活动版本：查询是否存在该文档（404 / 409 区分）
            exists = session.execute(
                select(DocumentVersion.doc_version_id)
                .where(DocumentVersion.document_id == doc_id).limit(1)
            ).first()
            if exists is None:
                raise ApiError(ERR_DOC_NOT_FOUND, details={"doc_id": doc_id})
            raise ApiError(ERR_DOC_STATE, details={"doc_id": doc_id,
                                                   "status": "no_active_version"})
        now = utcnow()
        session.execute(
            text("UPDATE document_version SET active_document_id = NULL, "
                 "status = 'DEPRECATED', deprecated_at = :now, deprecate_reason = :r, "
                 "revision = revision + 1, updated_at = :now, updated_by = :by "
                 "WHERE doc_version_id = :i"),
            {"now": now, "r": reason, "by": created_by, "i": version.doc_version_id},
        )
        session.execute(
            text("UPDATE chunk SET vector_state = 'PURGE_PENDING', "
                 "updated_at = :now, updated_by = :by "
                 "WHERE document_version_id = :i AND vector_state = 'DONE'"),
            {"now": now, "by": created_by, "i": version.doc_version_id},
        )
        session.execute(
            text("UPDATE knowledge_document SET status = 'DISABLED', "
                 "revision = revision + 1, updated_at = :now, updated_by = :by "
                 "WHERE doc_id = :d"),
            {"now": now, "by": created_by, "d": doc_id},
        )
        session.add(Outbox(
            public_id=new_public_id(),
            purpose="VECTOR_PURGE",
            operation_key=f"VECTOR_PURGE:{version.doc_version_id}",
            payload_json={"version_id": version.doc_version_id,
                          "collection": version.embedding_collection},
            created_by=created_by,
        ))
        record(session, event_code="knowledge_deprecate",
               subject_type="knowledge", subject_id=str(doc_id),
               object_type="document_version",
               object_id=str(version.doc_version_id),
               detail={"reason": reason}, created_by=created_by)
        return {"doc_version_id": version.doc_version_id, "status": "DEPRECATED",
                "reason": reason}

    # ---- 三类失效 2：从知识集移除（成员关系；M2-KN-04）--------------------------
    def remove_from_set(
        self, session: Any, ks_id: int, doc_version_id: int, *, created_by: str = "api",
    ) -> dict:
        """只改 knowledge_set_member → REMOVED；文档/chunk/向量/状态机全部不动。"""
        from backend.core.modules.knowledge.models import KnowledgeSetMember

        member = session.execute(
            select(KnowledgeSetMember).where(
                KnowledgeSetMember.ks_id == ks_id,
                KnowledgeSetMember.document_version_id == doc_version_id,
            )
        ).scalar_one_or_none()
        if member is None:
            raise ApiError(ERR_DOC_NOT_FOUND, details={
                "ks_id": ks_id, "doc_version_id": doc_version_id})
        member.status = "REMOVED"
        member.updated_at = utcnow()
        member.updated_by = created_by
        return {"member_id": member.member_id, "status": "REMOVED"}


def _content_type(doc_type: str) -> str:
    return {"MD": "text/markdown", "PDF": "application/pdf", "WORD":
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "EXCEL": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "HTML": "text/html"}.get(doc_type, "application/octet-stream")


def _put_original(key: str, data: bytes, content_type: str) -> None:
    """原件入 MinIO 原件桶（键前缀 knowledge/ 与分析运行大对象隔离；
    缺 OPS_MINIO_ENDPOINT 时仅登记键（开发态降级），生产环境必配）。"""
    import os

    from backend.settings import get_settings

    if not (os.environ.get("OPS_MINIO_ENDPOINT") or get_settings().minio_endpoint):
        logger.warning("MinIO 未配置，原件 %s 仅登记未上传（开发态降级）", key)
        return
    from backend.core.infrastructure.minio import ArtifactStore

    ArtifactStore().put_bytes(key, data, content_type=content_type)
