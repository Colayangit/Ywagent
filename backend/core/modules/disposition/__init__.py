"""business/disposition：处置模块（M1-WO-02：诊断 intents → WorkOrderService.execute_intent）。

DispositionService.execute_intent / execute_intent(intent, session) 为公开入口；
意图解析（create_ticket+policy→ticket_target）与主单写路径见 ticket 域 Service。
"""

from __future__ import annotations
