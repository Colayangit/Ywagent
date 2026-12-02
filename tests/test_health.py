"""/healthz 健康检查测试：httpx TestClient，本机无外部依赖也应 200 且不 crash。"""

from fastapi.testclient import TestClient

from backend.app import create_app


def test_healthz_ok_and_no_crash():
    app = create_app()
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("ok", "degraded")
    assert isinstance(body["degraded"], list)
    # 组件全集齐：db/redis/minio/neo4j/milvus/llm
    for name in ("db", "redis", "minio", "neo4j", "milvus", "llm"):
        assert name in body["components"]
        assert body["components"][name]["status"] in ("ok", "degraded", "disabled")


def test_request_id_echoed():
    app = create_app()
    client = TestClient(app)
    resp = client.get("/healthz", headers={"X-Request-ID": "test-rid-1"})
    assert resp.headers.get("X-Request-ID") == "test-rid-1"


def test_incident_endpoint_envelope():
    """incidents 端点已实装（M1-IN-04）：未带令牌 → 401 统一错误信封。"""
    app = create_app()
    client = TestClient(app)
    resp = client.get("/api/v1/incidents/some-ulid")
    assert resp.status_code == 401
    body = resp.json()
    assert body["code"] in ("AUTH-1002", "COMMON-0401")
    assert set(body.keys()) >= {"code", "message", "details", "request_id"}
