"""启动装配探测：LLM 可达性（M4-17 补全）。"""

from __future__ import annotations

import httpx

from backend.bootstrap.lifecycle import (
    BootstrapResult,
    ComponentState,
    init_model_registry,
)
from backend.settings import Settings


class _Resp:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _Client:
    last_url: str = ""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, headers=None):
        type(self).last_url = url
        return _Resp(200, {"data": [{"id": "m1"}, {"id": "m2"}]})


class _ErrorClient(_Client):
    def get(self, url, headers=None):
        return _Resp(503, None)


def test_llm_probe_ok(monkeypatch):
    monkeypatch.setattr(httpx, "Client", _Client)
    result = BootstrapResult()
    init_model_registry(Settings(llm_base_url="http://llm.local/v1"), result)
    state = result.components["llm"]
    assert state.status == "ok"
    assert state.detail.startswith("models=2")
    assert "source=OPS_LLM_BASE_URL" in state.detail
    assert _Client.last_url == "http://llm.local/v1/models"


def test_llm_probe_falls_back_to_db_route(monkeypatch):
    """环境变量未配置时，用库内默认 CHAT 路由探测（M4-19 表单化配置）。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(httpx, "Client", _Client)
    monkeypatch.setattr(
        lifecycle, "_db_chat_endpoint",
        lambda: ("http://dbgw.local/v1", "sk-db"))
    result = BootstrapResult()
    init_model_registry(Settings(), result)
    state = result.components["llm"]
    assert state.status == "ok"
    assert "source=model_route" in state.detail
    assert _Client.last_url == "http://dbgw.local/v1/models"


def test_llm_probe_http_error_is_degraded(monkeypatch):
    monkeypatch.setattr(httpx, "Client", _ErrorClient)
    result = BootstrapResult()
    init_model_registry(Settings(llm_base_url="http://llm.local/v1"), result)
    state = result.components["llm"]
    assert state.status == "degraded"
    assert "503" in state.detail


def test_llm_probe_missing_config_is_disabled(monkeypatch):
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(lifecycle, "_db_chat_endpoint", lambda: None)
    result = BootstrapResult()
    init_model_registry(Settings(), result)
    assert result.components["llm"].status == "disabled"
    assert "模型配置" in result.components["llm"].detail

def test_refresh_llm_component_self_heals_after_route_added(monkeypatch):
    """启动时无路由 → degraded；运行期补建默认 CHAT 路由后 /healthz 自愈。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(httpx, "Client", _Client)
    monkeypatch.setattr(lifecycle, "_db_chat_endpoint", lambda: None)
    result = BootstrapResult()
    init_model_registry(Settings(), result)
    assert result.components["llm"].status == "disabled"

    monkeypatch.setattr(
        lifecycle, "_db_chat_endpoint",
        lambda: ("http://dbgw.local/v1", "sk-db"))
    monkeypatch.setattr(lifecycle, "_last_llm_refresh", 0.0)
    changed = lifecycle.refresh_llm_component(result, Settings())
    assert changed is True
    assert result.components["llm"].status == "ok"
    assert "source=model_route" in result.components["llm"].detail

    # 已 ok 不再重探
    monkeypatch.setattr(lifecycle, "_last_llm_refresh", 0.0)
    assert lifecycle.refresh_llm_component(result, Settings()) is False


def test_refresh_llm_component_noop_without_route(monkeypatch):
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(lifecycle, "_db_chat_endpoint", lambda: None)
    result = BootstrapResult()
    init_model_registry(Settings(), result)
    monkeypatch.setattr(lifecycle, "_last_llm_refresh", 0.0)
    assert lifecycle.refresh_llm_component(result, Settings()) is False
    assert result.components["llm"].status == "disabled"


def test_refresh_llm_component_downgrades_when_route_removed(monkeypatch):
    """曾 ok，运行期库内路由被全部停用 → 健康检查必须降级，不再报告陈旧 ok。"""
    import backend.bootstrap.lifecycle as lifecycle

    result = BootstrapResult()
    result.mark(ComponentState(
        "llm", "ok", "models=3（source=model_route）",
        client={"base_url": "http://dbgw.local/v1"}))
    monkeypatch.setattr(lifecycle, "_db_chat_endpoint", lambda: None)
    monkeypatch.setattr(lifecycle, "_last_llm_refresh", 0.0)

    assert lifecycle.refresh_llm_component(result, Settings()) is True
    assert result.components["llm"].status == "degraded"
    assert "CHAT 路由" in result.components["llm"].detail


def test_refresh_llm_component_reprobes_when_endpoint_changed(monkeypatch):
    """库内默认 CHAT 端点发生变化（换供应商）→ 重探并刷新 client.base_url。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(httpx, "Client", _Client)
    result = BootstrapResult()
    result.mark(ComponentState(
        "llm", "ok", "models=2（source=model_route）",
        client={"base_url": "http://old.local/v1"}))
    monkeypatch.setattr(
        lifecycle, "_db_chat_endpoint", lambda: ("http://new.local/v1", None))
    monkeypatch.setattr(lifecycle, "_last_llm_refresh", 0.0)

    lifecycle.refresh_llm_component(result, Settings())
    assert result.components["llm"].status == "ok"
    assert result.components["llm"].client["base_url"] == "http://new.local/v1"


# ---------------------------------------------------------------------------
# 图数据库：可选组件（未配置 disabled，不计入 degraded）
# ---------------------------------------------------------------------------

def test_graph_disabled_when_not_configured(monkeypatch):
    """env 未配置且库内无默认连接 → disabled；服务仍视为健康。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(lifecycle, "_db_graph_uri", lambda: None)
    result = BootstrapResult()
    lifecycle.init_graph_driver(Settings(neo4j_uri=None), result)

    state = result.components["neo4j"]
    assert state.status == "disabled"
    assert result.degraded == []
    assert result.disabled == ["neo4j"]


def test_graph_probe_uses_default_connection_from_db(monkeypatch):
    """env 未配置但页面登记了默认连接 → 用库内 URI 探测。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(
        lifecycle, "_db_graph_uri", lambda: ("bolt://127.0.0.1:1", "connection=abc"))
    result = BootstrapResult()
    lifecycle.init_graph_driver(Settings(neo4j_uri=None), result)

    state = result.components["neo4j"]
    # 端口未监听 → degraded，并标明来源；不会退回 disabled
    assert state.status == "degraded"
    assert "connection=abc" in state.detail


def test_graph_degraded_when_configured_but_unreachable(monkeypatch):
    """显式配置了图库却连不上 → degraded（真实故障），但启动不退出。"""
    import backend.bootstrap.lifecycle as lifecycle

    monkeypatch.setattr(lifecycle, "_db_graph_uri", lambda: None)
    result = BootstrapResult()
    lifecycle.init_graph_driver(Settings(neo4j_uri="bolt://127.0.0.1:1"), result)

    assert result.components["neo4j"].status == "degraded"
    assert result.degraded == ["neo4j"]
    assert "source=OPS_NEO4J_URI" in result.components["neo4j"].detail


def test_refresh_graph_component_picks_up_page_connection(monkeypatch):
    """页面补建默认连接后，/healthz 的 neo4j 不必等重启即可转 ok/degraded。"""
    import backend.bootstrap.lifecycle as lifecycle

    result = BootstrapResult()
    result.mark(ComponentState("neo4j", "disabled", "未配置"))
    monkeypatch.setattr(
        lifecycle, "_db_graph_uri", lambda: ("bolt://127.0.0.1:1", "connection=abc"))
    monkeypatch.setattr(lifecycle, "_last_graph_refresh", 0.0)

    assert lifecycle.refresh_graph_component(result, Settings(neo4j_uri=None)) is True
    assert result.components["neo4j"].status == "degraded"
    assert "connection=abc" in result.components["neo4j"].detail


def test_refresh_graph_component_returns_to_disabled(monkeypatch):
    """页面删除默认连接后回到 disabled，而不是继续报 ok/degraded。"""
    import backend.bootstrap.lifecycle as lifecycle

    result = BootstrapResult()
    result.mark(ComponentState("neo4j", "ok", "source=connection=abc", client="bolt://x"))
    monkeypatch.setattr(lifecycle, "_db_graph_uri", lambda: None)
    monkeypatch.setattr(lifecycle, "_last_graph_refresh", 0.0)

    assert lifecycle.refresh_graph_component(result, Settings(neo4j_uri=None)) is True
    assert result.components["neo4j"].status == "disabled"
    assert result.degraded == []
