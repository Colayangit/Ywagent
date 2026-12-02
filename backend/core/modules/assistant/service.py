"""assistant 域 Service（M2-AC-01/02；03 §16、07 §2.0、方案 §6.6）。

- AssistantService.save_draft：PUT /assistant/config 草稿保存（assistant:manage）。
- AssistantService.publish：release 机制发布 —— 同一事务内 create_release(ASSISTANT)
  + activate（指针切换 + 激活历史，方案 §4.3），config 置 PUBLISHED。
- AssistantService.active_snapshot：读活动指针投影 → release_record.snapshot_json。
- assistant_config_contract_impl：shared/contracts.resolve_assistant_config 的
  core 实现（run 启动时装载；无活动发布返回 None → agent 内置默认）。
- RetrievalPort：RetrievalPortContract 的 core 实现（组合根 bind_retrieval 绑定）。
  数据范围（AC-02 数据维度）= assistant_config.knowledge_set_ids ∩ 用户
  resource_grant(KNOWLEDGE_SET) 授权；embedding 未配置时向量通道降级标注
  （degraded），精确/关键词通道仍可命中。
- KnowledgeToolPort：KnowledgeContract.retrieve 的 core 实现（工具 knowledge.search）。
"""

from __future__ import annotations

from typing import Any

from backend.core.modules.authorization.service import AuthorizationService
from backend.core.modules.release.service import ReleaseService
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence.base import current_session, transactional

OBJECT_TYPE_ASSISTANT = "ASSISTANT"

_DEFAULT_ROUTES: dict[str, str] = {}   # 空 = 全部落平台默认路由（ModelGateway 回退）


def _svc() -> "AssistantService":
    return AssistantService()


# ---- assistant_config CRUD + 发布（Router 只调本类） -----------------------------

class AssistantService:
    """assistant_config 编制/发布/活动快照（03 §16）。"""

    @transactional()
    def save_draft(
        self, *, name: str, capability_routes: dict[str, str],
        knowledge_set_ids: list[int], tool_enabled: dict[str, Any],
        prompt_template_ref: str | None = None, config_id: int | None = None,
        operator: str = "api",
    ) -> dict:
        """保存草稿：config_id 缺省新建 DRAFT；存在则全量覆盖 + revision CAS 递增。
        已 PUBLISHED 的配置再保存 = 开新草稿态（下个版本快照以保存内容为准）。"""
        session = current_session()
        assert session is not None
        from backend.core.modules.assistant.models import AssistantConfig

        now = utcnow()
        if config_id is not None:
            cfg = session.get(AssistantConfig, int(config_id))
            if cfg is None:
                raise ApiError("COMMON-0404", details={"resource": "assistant_config",
                                                       "id": config_id})
            cfg.name = name
            cfg.capability_routes_json = dict(capability_routes or _DEFAULT_ROUTES)
            cfg.knowledge_set_ids = [int(k) for k in (knowledge_set_ids or [])]
            cfg.tool_enabled_json = dict(tool_enabled or {})
            cfg.prompt_template_ref = prompt_template_ref
            cfg.revision = int(cfg.revision) + 1
            cfg.updated_at = now
            cfg.updated_by = operator
            session.flush()
            return self._view(cfg)
        cfg = AssistantConfig(
            public_id=new_public_id(), name=name,
            capability_routes_json=dict(capability_routes or _DEFAULT_ROUTES),
            knowledge_set_ids=[int(k) for k in (knowledge_set_ids or [])],
            tool_enabled_json=dict(tool_enabled or {}),
            prompt_template_ref=prompt_template_ref,
            status="DRAFT", created_by=operator, updated_by=operator,
        )
        session.add(cfg)
        session.flush()
        return self._view(cfg)

    @transactional()
    def publish(self, config_id: int, operator: str = "api") -> dict:
        """发布（04 §12 口径）：release_record(ASSISTANT) 快照 + 指针切换 +
        激活历史（ReleaseService.activate 同事务）→ config 置 PUBLISHED。"""
        session = current_session()
        assert session is not None
        from backend.core.modules.assistant.models import AssistantConfig

        cfg = session.get(AssistantConfig, int(config_id))
        if cfg is None:
            raise ApiError("COMMON-0404", details={"resource": "assistant_config",
                                                   "id": config_id})
        snapshot = {
            "config_id": int(cfg.config_id),
            "public_id": cfg.public_id,
            "name": cfg.name,
            "capability_routes": dict(cfg.capability_routes_json or {}),
            "knowledge_set_ids": [int(k) for k in (cfg.knowledge_set_ids or [])],
            "tool_enabled": dict(cfg.tool_enabled_json or {}),
            "prompt_template_ref": cfg.prompt_template_ref,
        }
        release = ReleaseService().create_release(
            OBJECT_TYPE_ASSISTANT, str(int(cfg.config_id)), snapshot, operator=operator)
        activated = ReleaseService().activate(
            OBJECT_TYPE_ASSISTANT, str(int(cfg.config_id)),
            int(release["release_id"]), operator=operator)
        cfg.status = "PUBLISHED"
        cfg.revision = int(cfg.revision) + 1
        cfg.updated_at = utcnow()
        cfg.updated_by = operator
        session.flush()
        return {**self._view(cfg), "release": activated}

    @transactional()
    def active_snapshot(self) -> dict | None:
        """活动发布快照（指针投影）：无活动发布返回 None（agent 走内置默认）。"""
        session = current_session()
        assert session is not None
        pointer = ReleaseService().latest_pointer(OBJECT_TYPE_ASSISTANT)
        if pointer is None:
            return None
        rel = ReleaseService().get_release(int(pointer["release_id"]))
        snap = dict(rel.get("snapshot_json") or {})
        snap["release_record_id"] = rel.get("public_id")
        snap["release_version"] = rel.get("version")
        return snap

    @transactional()
    def get_config(self, config_id: int) -> dict:
        session = current_session()
        assert session is not None
        from backend.core.modules.assistant.models import AssistantConfig

        cfg = session.get(AssistantConfig, int(config_id))
        if cfg is None:
            raise ApiError("COMMON-0404", details={"resource": "assistant_config",
                                                   "id": config_id})
        return self._view(cfg)

    @staticmethod
    def _view(cfg: Any) -> dict:
        return {
            "config_id": int(cfg.config_id), "public_id": cfg.public_id,
            "name": cfg.name,
            "capability_routes": dict(cfg.capability_routes_json or {}),
            "knowledge_set_ids": [int(k) for k in (cfg.knowledge_set_ids or [])],
            "tool_enabled": dict(cfg.tool_enabled_json or {}),
            "prompt_template_ref": cfg.prompt_template_ref,
            "status": cfg.status, "revision": int(cfg.revision),
        }


# ---- shared/contracts 契约实现（组合根绑定；agent 禁 import core） ---------------

def assistant_config_contract_impl() -> dict | None:
    """contracts.resolve_assistant_config 绑定实现：活动发布快照（无则 None）。"""
    return _svc().active_snapshot()


class RetrievalPort:
    """RetrievalPortContract 的 core 实现（组合根 bind_retrieval 绑定）。

    search(req, run_token) → {"citations", "summary", "degraded", "items", "total"}。
    数据范围（AC-02）：knowledge_set_ids（assistant 配置）∩ 用户 KNOWLEDGE_SET 授权；
    身份只传 run_token（core authorization 权威解析，deny-only）。
    """

    def search(self, req: dict[str, Any], run_token: str) -> dict[str, Any]:
        from backend.core.modules.knowledge.service import KnowledgeSearchService
        from backend.shared.persistence.base import transactional as _tx

        auth = AuthorizationService()
        ctx = auth.resolve_auth_context(run_token)   # AUTH-1403 deny-only
        configured = [int(k) for k in (req.get("knowledge_set_ids") or [])]
        query = str(req.get("query") or "")
        top_k = int(req.get("top_k") or 8)

        @transactional("REQUIRED")
        def _scope() -> list[int]:
            return auth.granted_resource_ids(
                current_session(), ctx.user_id, "KNOWLEDGE_SET", configured)

        allowed = _scope()
        if not allowed or not query.strip():
            return {"citations": [], "items": [], "degraded": [],
                    "summary": "命中 0 段", "total": 0,
                    "knowledge_set_scope": allowed}

        @_tx()
        def _search() -> dict:
            return KnowledgeSearchService().search(
                current_session(), allowed, query, top_k=top_k)

        result = _search()
        return {
            "citations": result.get("citations") or [],
            "items": result.get("items") or [],
            "degraded": result.get("degraded") or [],
            "summary": f"命中 {result.get('total', 0)} 段（degraded: "
                       f"{','.join(result.get('degraded') or []) or '无'}）",
            "total": result.get("total", 0),
            "knowledge_set_scope": allowed,
        }


class KnowledgeToolPort:
    """KnowledgeContract.retrieve 的 core 实现（工具 knowledge.search；
    数据范围同 RetrievalPort：入参知识集 ∩ 用户授权）。"""

    def retrieve(self, query: str, knowledge_set_ids: list[str], run_token: str) -> dict[str, Any]:
        from backend.core.modules.knowledge.service import KnowledgeSearchService

        auth = AuthorizationService()
        ctx = auth.resolve_auth_context(run_token)
        configured = [int(k) for k in (knowledge_set_ids or []) if str(k).strip().lstrip("-").isdigit()]

        @transactional("REQUIRED")
        def _scope() -> list[int]:
            return auth.granted_resource_ids(
                current_session(), ctx.user_id, "KNOWLEDGE_SET", configured)

        allowed = _scope()
        if not allowed or not str(query).strip():
            return {"total": 0, "chunks": [], "knowledge_set_scope": allowed}

        @transactional()
        def _search() -> dict:
            return KnowledgeSearchService().search(
                current_session(), allowed, str(query), top_k=8)

        result = _search()
        return {"total": result.get("total", 0),
                "chunks": result.get("items") or [],
                "citations": result.get("citations") or [],
                "knowledge_set_scope": allowed}
