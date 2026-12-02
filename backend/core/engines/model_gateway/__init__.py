"""engines/model_gateway：模型网关（Chat/Embedding/Rerank 三适配协议、路由、熔断、用量）。

接口协议：02 §7（同步门面 core Service/Celery worker；异步门面 agent 经
shared/contracts.ModelContract.async_gateway）。禁止 import backend.core.modules（分层契约）。
"""

from backend.core.engines.model_gateway.engine import (
    AsyncIterator,  # noqa: F401  re-export
    AsyncModelGateway,
    ModelGateway,
    ModelGatewayStub,
    ResolvedRoute,
)

__all__ = ["AsyncModelGateway", "ModelGateway", "ModelGatewayStub", "ResolvedRoute"]
