"""REST v1 路由聚合（07 §2 端点，一模块一文件）。"""

from fastapi import APIRouter

from backend.core.api.ingest import alerts as ingest_alerts
from backend.core.api.v1 import (
    analyses,
    assistant,
    assets,
    auth,
    conversation,
    datasources,
    incidents,
    jobs,
    knowledge,
    metrics,
    outbox,
    probes,
    rules,
    tickets,
    topology,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth.router)
api_v1_router.include_router(ingest_alerts.router)
api_v1_router.include_router(incidents.router)
api_v1_router.include_router(analyses.router)
api_v1_router.include_router(tickets.router)
api_v1_router.include_router(rules.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(outbox.router)
api_v1_router.include_router(metrics.router)
api_v1_router.include_router(datasources.router)
api_v1_router.include_router(probes.router)
api_v1_router.include_router(assets.router)
api_v1_router.include_router(assets.match_router)
api_v1_router.include_router(topology.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(assistant.router)
api_v1_router.include_router(conversation.router)
