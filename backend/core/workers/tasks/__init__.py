"""任务实现注册（一任务类型一文件，04 各状态机动作随业务工卡落地）。"""

from backend.core.workers.tasks.diagnosis import diagnosis_execute  # noqa: F401
from backend.core.workers.tasks.document import (  # noqa: F401  # M2-KN-02/04 q.document
    document_index_consistency,
    document_process,
    document_vector_purge,
)
from backend.core.workers.tasks.episode import episode_merge  # noqa: F401  # M1-AL-03 q.episode
from backend.core.workers.tasks.job_scans import pending_rescan, retry_due  # noqa: F401
from backend.core.workers.tasks.lease_recover import lease_recover  # noqa: F401
from backend.core.workers.tasks.metric import metric_aggregate, metric_collect  # noqa: F401  # M1-MT-03 q.metric
from backend.core.workers.tasks.outbox_tasks import (  # noqa: F401
    outbox_dispatch,
    outbox_dispatch_scan,
    outbox_sent_timeout,
)
from backend.core.workers.tasks.partition import partition_maintainer  # noqa: F401  # M1-MT-01 q.maintenance
