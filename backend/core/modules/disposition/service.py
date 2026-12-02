"""business/disposition：处置意图执行入口（M1-WO-02；03 §21）。

诊断编排第 7 步（候选落库后）同事务调用：解析 create_ticket 意图 + policy
→ ticket_target 映射 → WorkOrderService.execute_intent（主单 CREATE / 复用追加
APPEND，SAVEPOINT 隔离并发冲突）。本模块只做意图适配，主单写路径收敛在
ticket 域 Service（跨模块只经 Service 层）。
"""

from __future__ import annotations

from typing import Any


class DispositionService:
    """处置域 Service（orchestrator / Router 只经本类）。"""

    def execute_intent(self, session: Any, intent: dict) -> dict:
        """诊断 result_json.intents 逐条执行；返回 {created/appended/operation_key}。"""
        from backend.core.modules.ticket.service import WorkOrderService

        return WorkOrderService().execute_intent(session, intent)


def execute_intent(intent: dict, session: Any) -> dict:
    """任务卡签名：execute_intent(intent, session)——同 DispositionService。"""
    return DispositionService().execute_intent(session, intent)
