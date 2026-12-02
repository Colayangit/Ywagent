"""会话查询端点（07 §2.0）。"""

from fastapi import APIRouter, Depends, Query

from backend.core.modules.conversation.service import ConversationService
from backend.shared.security.deps import AuthContext, require_permission

router = APIRouter(prefix="/conversations", tags=["conversation"])


@router.get("")
def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: AuthContext = Depends(require_permission("agent:chat")),
) -> dict:
    return ConversationService().list_conversations(user.user_id, page, page_size)


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: AuthContext = Depends(require_permission("agent:chat")),
) -> dict:
    return {"data": ConversationService().get_conversation(conversation_id, user.user_id)}


@router.get("/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    user: AuthContext = Depends(require_permission("agent:chat")),
) -> dict:
    return {"data": ConversationService().read_messages(conversation_id, user.user_id, limit)}
