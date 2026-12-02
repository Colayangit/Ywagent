"""modules/rule_mgmt：规则构建（草稿/发布双通道、回放、YAML 导入）——03 §10。

Service/Repository 已随 M1-RU 工卡落地；跨模块取数经 adapter（Service 公开接口，
AGENTS 原则 7）；规则引擎本体在 core/engines/rule。
"""

from backend.core.modules.rule_mgmt.adapter import ServiceEvidenceAdapter  # noqa: F401
from backend.core.modules.rule_mgmt.models import (  # noqa: F401
    RuleRuleDep,
    RuleSet,
    RuleVersion,
)
from backend.core.modules.rule_mgmt.service import RuleService  # noqa: F401
