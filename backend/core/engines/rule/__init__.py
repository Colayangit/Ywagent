"""engines/rule：规则引擎（双 Schema 校验/三值求值/编译期 DAG/判定表）——02 §5。

接口协议：EvidenceSourcePort（ports.py，进程内适配器在 modules/rule_mgmt/adapter）。
禁止 import business.*（依赖白名单 01 §2）；禁止 eval（方案 §4.4）。
"""

from backend.core.engines.rule.engine import *  # noqa: F401,F403
from backend.core.engines.rule.evaluator import *  # noqa: F401,F403
from backend.core.engines.rule.ports import *  # noqa: F401,F403
from backend.core.engines.rule.validator import *  # noqa: F401,F403
from backend.core.engines.rule.verdict import *  # noqa: F401,F403
