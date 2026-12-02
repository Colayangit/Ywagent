"""business/diagnosis：诊断执行（M1-DG；03 §7、06 §5.3/§5.4、04 §5）。

- models：analysis_run / evidence ORM（迁移 m1_0005_diagnostics）；
- fingerprint：输入指纹七要素（02 §6.2）；
- adapter：EvidenceSourcePort 适配 + unavailable_sources 登记 / 回放快照端口；
- service：submit_diagnosis 复用三分支、查询、事实卡 DTO、historical 回放；
- orchestrator：diagnosis.execute worker 编排 + DG-07 崩溃置 FAILED。
"""

from backend.core.modules.diagnosis.models import AnalysisRun, Evidence

__all__ = ["AnalysisRun", "Evidence"]
