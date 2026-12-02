"""ConversationContract 的消息持久化实现，复用基线会话与消息表。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Column, MetaData, Table, Text, insert, text, update

from backend.core.modules.authorization.service import AuthorizationService
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence.base import current_session, transactional
from backend.shared.persistence.dialects.upsert import upsert


_MESSAGE = Table(
    "message", MetaData(),
    Column("public_id"), Column("session_id"), Column("role"),
    Column("content", Text), Column("client_message_id"),
    Column("created_at"), Column("created_by"), Column("updated_at"), Column("updated_by"),
)


class ConversationService:
    @transactional()
    def open_for_message(self, user_id: int, assistant_id: str, client_message_id: str) -> str:
        session = current_session()
        owner = session.execute(text(
            "SELECT sys_user_id FROM public.sys_user WHERE sys_user_id = :id FOR UPDATE"
        ), {"id": user_id}).scalar_one_or_none()
        if owner is None:
            raise ApiError("AUTH-1403")
        key = {"assistant": assistant_id, "client_message_id": client_message_id}
        params = {"owner": user_id, "assistant": assistant_id, "client": client_message_id}
        existing = session.execute(text(
            "SELECT public_id FROM session_state WHERE user_id = :owner "
            "AND dynamic_state_json->'initial_message'->>'assistant' = :assistant "
            "AND dynamic_state_json->'initial_message'->>'client_message_id' = :client"
        ), params).scalar_one_or_none()
        if existing is not None:
            return str(existing)
        public_id = new_public_id()
        session.execute(text(
            "INSERT INTO session_state (public_id, user_id, mode, dynamic_state_json, created_by) "
            "VALUES (:public_id, :owner, 'CHAT', CAST(:state AS JSON), :actor)"
        ), {"public_id": public_id, "owner": user_id, "state": json.dumps({"initial_message": key}),
            "actor": str(user_id)})
        return public_id

    @transactional()
    def list_conversations(self, user_id: int, page: int, page_size: int) -> dict[str, Any]:
        session = current_session()
        params = {"user_id": user_id, "limit": page_size, "offset": (page - 1) * page_size}
        rows = session.execute(text(
            "SELECT public_id AS conversation_id, created_at, last_active_at FROM session_state "
            "WHERE user_id = :user_id ORDER BY COALESCE(last_active_at, created_at) DESC, session_id DESC "
            "LIMIT :limit OFFSET :offset"
        ), params).mappings().all()
        total = session.execute(text(
            "SELECT count(*) FROM session_state WHERE user_id = :user_id"
        ), {"user_id": user_id}).scalar_one()
        return {"data": [dict(row) for row in rows], "page": page,
                "page_size": page_size, "total": total}

    @transactional()
    def get_conversation(self, conversation_id: str, user_id: int) -> dict[str, Any]:
        conversation = self._session_row(current_session(), conversation_id)
        if conversation.user_id != user_id:
            raise ApiError("AUTH-1403")
        return {"conversation_id": conversation_id, "created_at": conversation.created_at,
                "last_active_at": conversation.last_active_at}

    @transactional()
    def read_messages(self, conversation_id: str, user_id: int, limit: int) -> list[dict[str, Any]]:
        self.get_conversation(conversation_id, user_id)
        return self.list_messages(conversation_id, limit)

    @staticmethod
    def _session_row(session: Any, conversation_id: str) -> Any:
        row = session.execute(text(
            "SELECT session_id, user_id, created_at, last_active_at "
            "FROM session_state WHERE public_id = :pid"
        ), {"pid": conversation_id}).one_or_none()
        if row is None:
            raise ApiError("COMMON-0404", details={"resource": "conversation", "id": conversation_id})
        return row

    @transactional()
    def append_user_message(
        self, conversation_id: str, client_message_id: str, content: str, run_id: str,
    ) -> dict[str, Any]:
        session = current_session()
        conversation = self._session_row(session, conversation_id)
        public_id = new_public_id()
        now = utcnow()
        upsert(session, _MESSAGE, ("session_id", "client_message_id"), {
            "public_id": public_id, "session_id": conversation.session_id,
            "role": "user", "content": content, "client_message_id": client_message_id,
            "created_at": now, "created_by": str(conversation.user_id),
            "updated_at": now, "updated_by": str(conversation.user_id),
        })
        saved = session.execute(text(
            "SELECT message_id, public_id, content FROM message "
            "WHERE session_id = :session_id AND client_message_id = :client_id"
        ), {"session_id": conversation.session_id, "client_id": client_message_id}).one()
        if saved.content != content:
            raise ApiError("COMMON-1409", details={"field": "client_message_id"})
        if saved.public_id == public_id:
            session.execute(text(
                "UPDATE session_state SET last_active_at = :now WHERE session_id = :id"
            ), {"id": conversation.session_id, "now": now})
        return {"message_id": saved.public_id, "message_pk": saved.message_id,
                "duplicate": saved.public_id != public_id}

    @transactional()
    def append_message(
        self, conversation_id: str, role: str, content: dict[str, Any], run_id: str,
    ) -> str:
        session = current_session()
        conversation = self._session_row(session, conversation_id)
        public_id = new_public_id()
        now = utcnow()
        session.execute(insert(_MESSAGE).values(
            public_id=public_id, session_id=conversation.session_id, role=role,
            content=json.dumps({**content, "run_id": run_id}, ensure_ascii=False),
            created_at=now, created_by="agent", updated_at=now, updated_by="agent",
        ))
        return public_id

    @transactional()
    def finalize_message(self, message_id: str, content: dict[str, Any], status: str) -> None:
        session = current_session()
        session.execute(update(_MESSAGE).where(
            _MESSAGE.c.public_id == message_id, _MESSAGE.c.role == "assistant",
        ).values(content=json.dumps({**content, "status": status}, ensure_ascii=False),
                 updated_at=utcnow(), updated_by="agent"))

    @transactional()
    def list_messages(self, conversation_id: str, limit: int = 50) -> list[dict[str, Any]]:
        session = current_session()
        conversation = self._session_row(session, conversation_id)
        perm_version = AuthorizationService().resolve_permissions(conversation.user_id)["perm_version"]
        rows = session.execute(text(
            "SELECT public_id, role, content, created_at FROM message WHERE session_id = :id "
            "ORDER BY message_id DESC LIMIT :limit"
        ), {"id": conversation.session_id, "limit": limit}).all()
        messages: list[dict[str, Any]] = []
        for row in rows:
            metadata = {"message_id": row.public_id, "created_at": row.created_at, "role": row.role}
            if row.role == "user":
                messages.append({**metadata, "content": row.content})
                continue
            try:
                saved = json.loads(row.content or "null")
            except ValueError:
                continue
            if isinstance(saved, dict) and saved.get("perm_version") == perm_version:
                messages.append({**metadata, "content": saved.get("text", ""),
                                 "citations": saved.get("citations", [])})
        return messages
