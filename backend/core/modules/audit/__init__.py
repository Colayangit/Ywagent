"""business/audit：审计登记模块（M0-AU-01，03 §19）。

- AuditRecorder.record(session, ...)：security-critical 类，与业务变更同事务。
- record_standalone(...)：拒绝类（登录失败/越权拒绝），REQUIRES_NEW 独立提交。
"""

from backend.core.modules.audit.recorder import AuditRecorder, record, record_standalone

__all__ = ["AuditRecorder", "record", "record_standalone"]
