"""持久化基础设施（base/repositories/dialects/active_key/biz_no/upsert）。"""

from backend.shared.persistence.active_key import (
    active_key_clear,
    active_key_new,
    activate,
    deactivate,
)
from backend.shared.persistence.base import (
    Repository,
    create_engine_and_sessionmaker,
    current_session,
    guarded_update,
    set_default_sessionmaker,
    transactional,
)
from backend.shared.persistence.biz_no import next_biz_no
from backend.shared.persistence.dialects.upsert import (
    build_dameng_upsert_sql,
    upsert,
)

__all__ = [
    "Repository",
    "activate",
    "active_key_clear",
    "active_key_new",
    "build_dameng_upsert_sql",
    "create_engine_and_sessionmaker",
    "current_session",
    "deactivate",
    "guarded_update",
    "next_biz_no",
    "set_default_sessionmaker",
    "transactional",
    "upsert",
]
