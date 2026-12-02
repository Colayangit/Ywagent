"""business/ticket：工单管理（M1-WO-01~04：内置工单主单状态机/操作流水/outbox 适配）。

Service：WorkOrderService（execute_intent/append/close/apply_transition/查询）；
TicketOutboxPort（purpose=TICKET，BUILTIN 回写主单状态，HTTP M4）。
"""

from __future__ import annotations
