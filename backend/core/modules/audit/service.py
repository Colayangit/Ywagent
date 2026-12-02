"""audit Service 门面（跨模块唯一合法路径：from backend.core.modules.audit.service import ...）。"""

from backend.core.modules.audit.models import AuditLog
from backend.core.modules.audit.recorder import AuditRecorder, record, record_standalone

__all__ = ["AuditLog", "AuditRecorder", "record", "record_standalone"]
