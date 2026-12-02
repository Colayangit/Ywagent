"""启动装配生命周期（01 §5 启动装配，Composition Root 骨架）。

装配顺序（01 §5，步骤 1~8 本次落实，9~15 留接口）：
    1  load_config            # settings.py（Pydantic Settings）
    2  setup_logging_tracing  # common/logging.py
    3  init_db_engine         # SQLAlchemy Engine + SELECT 1 —— 失败(且已配置) → FatalBootstrapError 退出非零
    4  init_redis             # 连接池 + PING               —— 失败(且已配置) → FatalBootstrapError 退出非零
    5  init_storage           # MinIO client + bucket 自检  —— 失败 → degraded 继续
    6  init_graph_driver      # Neo4j driver                —— 失败 → degraded 继续
    7  init_vector_store      # Milvus 集合自检             —— 失败 → degraded 继续
    8  init_model_registry    # 模型服务探测（LLM base_url） —— 失败 → degraded 继续
    9~15 build_engines / register_rule_operators / register_task_contracts /
        build_services / build_agent / mount_api / warmups
        —— 见 backend/bootstrap/composition.py（register_engines、build_agent）

连接串缺失（本机无外部依赖）时：3/4 同样按 degraded 处理而非退出，保证可本地启动；
生产环境配置了 DSN 却连不上，才按 01 §5 失败策略退出非零。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.shared.common.logging import setup_logging
from backend.settings import Settings, get_settings

logger = logging.getLogger(__name__)


class FatalBootstrapError(RuntimeError):
    """步骤 3（主库）/4（Redis）初始化失败 → 进程退出非零（01 §5 失败策略）。"""


@dataclass
class ComponentState:
    """单个依赖组件的装配结果。"""

    name: str
    status: str = "ok"          # ok | degraded | disabled
    detail: str = ""
    client: Any = None          # 建立的 client/engine（degraded 时为 None）


@dataclass
class BootstrapResult:
    """装配结果（app.state.bootstrap），供 /healthz 与 /metrics 呈现。"""

    components: dict[str, ComponentState] = field(default_factory=dict)

    @property
    def degraded(self) -> list[str]:
        return sorted(n for n, c in self.components.items() if c.status != "ok")

    def mark(self, state: ComponentState) -> None:
        self.components[state.name] = state
        if state.status == "ok":
            logger.info("component %s ready", state.name)
        else:
            logger.warning("component %s %s: %s", state.name, state.status, state.detail)


# ---------------------------------------------------------------------------
# 步骤 3：主库
# ---------------------------------------------------------------------------

def init_db_engine(settings: Settings, result: BootstrapResult) -> None:
    """SQLAlchemy Engine（同步）+ SELECT 1；方言探测（kingbase/dameng）。"""
    if not settings.db_dsn:
        result.mark(ComponentState("db", "degraded", "未配置 OPS_DB_DSN（本机降级模式）"))
        return
    try:
        from sqlalchemy import create_engine, text

        if settings.db_dsn.startswith("kingbase"):
            # 金仓方言注册（01 §2.1 / 06 附录 A.1）
            import backend.shared.persistence.dialects.kingbase.dialect  # noqa: F401

        engine = create_engine(settings.db_dsn, echo=settings.db_echo, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        result.mark(ComponentState("db", "ok", client=engine))
    except Exception as exc:  # noqa: BLE001 —— 01 §5：主库失败 → 退出非零
        raise FatalBootstrapError(f"主库初始化失败: {exc}") from exc


# ---------------------------------------------------------------------------
# 步骤 4：Redis
# ---------------------------------------------------------------------------

def init_redis(settings: Settings, result: BootstrapResult) -> None:
    """Redis 连接池 + PING。"""
    if not settings.redis_url:
        result.mark(ComponentState("redis", "degraded", "未配置 OPS_REDIS_URL（本机降级模式）"))
        return
    try:
        import redis as redis_lib

        client = redis_lib.Redis.from_url(
            settings.redis_url, socket_connect_timeout=2, socket_timeout=2
        )
        client.ping()
        result.mark(ComponentState("redis", "ok", client=client))
    except Exception as exc:  # noqa: BLE001 —— 01 §5：Redis 失败 → 退出非零
        raise FatalBootstrapError(f"Redis 初始化失败: {exc}") from exc


# ---------------------------------------------------------------------------
# 步骤 5：MinIO
# ---------------------------------------------------------------------------

def init_storage(settings: Settings, result: BootstrapResult) -> None:
    """MinIO client + bucket 自检；失败 → degraded（运行期按引擎语义降级）。"""
    if not settings.minio_endpoint:
        result.mark(ComponentState("minio", "degraded", "未配置 OPS_MINIO_ENDPOINT"))
        return
    try:
        # MinIO 健康探测：官方 S3 API /minio/health/live（HTTP 200 即存活），
        # 零额外依赖；bucket 级自检由 storage 引擎负责（TODO M1）。
        import httpx

        base = settings.minio_endpoint.rstrip("/")
        resp = httpx.get(f"{base}/minio/health/live", timeout=5, follow_redirects=False)
        if resp.status_code == 200:
            result.mark(ComponentState("minio", "ok", client=base))
        else:
            result.mark(ComponentState("minio", "degraded", f"health={resp.status_code}"))
    except NotImplementedError as exc:
        result.mark(ComponentState("minio", "degraded", str(exc)))
    except Exception as exc:  # noqa: BLE001 —— 步骤 5~8 失败降级（01 §5）
        result.mark(ComponentState("minio", "degraded", str(exc)[:120]))


# ---------------------------------------------------------------------------
# 步骤 6：Neo4j
# ---------------------------------------------------------------------------

def init_graph_driver(settings: Settings, result: BootstrapResult) -> None:
    """Neo4j driver（懒连接）+ connectivity 探测。"""
    if not settings.neo4j_uri:
        result.mark(ComponentState("neo4j", "degraded", "未配置 OPS_NEO4J_URI"))
        return
    try:
        # Neo4j 可达性探测：bolt 端口 TCP 连通（零额外依赖）；bolt 会话在 graph 引擎落地时接入（TODO M1）。
        import socket as _socket
        from urllib.parse import urlparse

        u = urlparse(settings.neo4j_uri)
        host, port = u.hostname or "", u.port or 7687
        if not host:
            raise ValueError(f"neo4j uri 无主机: {settings.neo4j_uri}")
        with _socket.create_connection((host, port), timeout=5):
            result.mark(ComponentState("neo4j", "ok", client=settings.neo4j_uri))
    except NotImplementedError as exc:
        result.mark(ComponentState("neo4j", "degraded", str(exc)))
    except Exception as exc:  # noqa: BLE001
        result.mark(ComponentState("neo4j", "degraded", str(exc)[:120]))


# ---------------------------------------------------------------------------
# 步骤 7：Milvus
# ---------------------------------------------------------------------------

def init_vector_store(settings: Settings, result: BootstrapResult) -> None:
    """Milvus（standalone/Lite 同 SDK）集合自检。"""
    if not settings.milvus_uri:
        result.mark(ComponentState("milvus", "degraded", "未配置 OPS_MILVUS_URI"))
        return
    try:
        # TODO(M1): pymilvus 落地 list_collections 自检
        raise NotImplementedError("Milvus 探测未实现（骨架占位）")
    except NotImplementedError as exc:
        result.mark(ComponentState("milvus", "degraded", str(exc)))


# ---------------------------------------------------------------------------
# 步骤 8：模型服务
# ---------------------------------------------------------------------------

def init_model_registry(settings: Settings, result: BootstrapResult) -> None:
    """从 model_provider/config/route 装载路由表，并对 LLM base_url 做探测。"""
    if not settings.llm_base_url:
        result.mark(ComponentState("llm", "degraded", "未配置 OPS_LLM_BASE_URL"))
        return
    try:
        # TODO(M1): httpx GET {base_url}/models 或厂商健康端点探测 + 路由表装载
        raise NotImplementedError("模型服务探测未实现（骨架占位）")
    except NotImplementedError as exc:
        result.mark(ComponentState("llm", "degraded", str(exc)))


# ---------------------------------------------------------------------------
# 组合入口
# ---------------------------------------------------------------------------

def run_bootstrap(settings: Settings | None = None) -> BootstrapResult:
    """步骤 1~8 顺序装配；3/4 失败抛 FatalBootstrapError（进程退出非零）。"""
    settings = settings or get_settings()
    result = BootstrapResult()

    # 1 load_config
    # 2 setup_logging_tracing
    setup_logging(settings.log_level)
    # 3 init_db_engine —— FatalBootstrapError 直接向上抛，由进程入口 sys.exit(1)
    init_db_engine(settings, result)
    # 4 init_redis
    init_redis(settings, result)
    # 5~8 degraded 继续
    init_storage(settings, result)
    init_graph_driver(settings, result)
    init_vector_store(settings, result)
    init_model_registry(settings, result)
    return result
