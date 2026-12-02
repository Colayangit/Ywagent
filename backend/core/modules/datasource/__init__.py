"""business/datasource：数据源（连接器：表/HTTP、采集、水位）——03 §11。

M1-DS-01 已落地：Datasource ORM + DataSourceService（CRUD/test_connection/preview，
HTTP 经 EgressGuard；脱敏预览 ≤20 行）。TABLE 连接器（金仓外部库）留 TODO M1-DS-02。
"""

from backend.core.modules.datasource.models import Datasource
from backend.core.modules.datasource.service import DataSourceService

__all__ = ["DataSourceService", "Datasource"]
