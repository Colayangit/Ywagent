"""数据源「平台主库」保护：只拦同一实例的同一个库。

现场常见「系统库与业务库同实例、仅库名不同」，必须放行；
换主机写法（127.0.0.1 / localhost / 本机网卡 IP）不能绕开拦截。
不连真实数据库，只校验判定与 DS-1002 抛出。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.core.modules.datasource import service as ds_service
from backend.shared.common.errors import ApiError
from backend.shared.security.egress import EgressDenied, EgressGuard

PLATFORM_DSN = "kingbase+psycopg2://ywops:pw@127.0.0.1:54321/yw_agent"


@pytest.fixture
def platform(monkeypatch):
    monkeypatch.setattr(
        ds_service, "get_settings",
        lambda: SimpleNamespace(db_dsn=PLATFORM_DSN),
    )


def _params(host="127.0.0.1", port=54321, database="yw_agent"):
    return {"driver": "kingbase", "host": host, "port": port,
            "database": database, "user": "ywops"}


def test_platform_db_itself_is_rejected(platform):
    with pytest.raises(ApiError) as exc:
        ds_service._assert_not_platform_db(_params())
    assert exc.value.code == "DS-1002"


def test_same_instance_other_database_is_allowed(platform):
    # 系统库与业务库同实例、不同库：放行
    ds_service._assert_not_platform_db(_params(database="yw_business"))
    ds_service._assert_not_platform_db(_params(database="yw_demo"))


def test_same_database_other_instance_is_allowed(platform):
    ds_service._assert_not_platform_db(_params(host="192.0.2.10", database="yw_agent"))


def test_same_database_other_port_is_allowed(platform):
    ds_service._assert_not_platform_db(_params(port=5432, database="yw_agent"))


def test_loopback_spelling_cannot_bypass(platform):
    for host in ("localhost", "127.0.0.1"):
        with pytest.raises(ApiError) as exc:
            ds_service._assert_not_platform_db(_params(host=host))
        assert exc.value.code == "DS-1002"


def test_database_name_case_cannot_bypass(platform):
    """库名大小写不应绕过平台主库保护（Kingbase/Oracle 兼容模式会折叠标识符）。"""
    for database in ("YW_AGENT", "Yw_Agent"):
        with pytest.raises(ApiError) as exc:
            ds_service._assert_not_platform_db(_params(database=database))
        assert exc.value.code == "DS-1002"


def test_nic_ip_of_local_host_cannot_bypass(platform):
    local = sorted(ip for ip in ds_service._local_ips()
                   if not ip.startswith("127.") and ip != "::1")
    if not local:
        pytest.skip("本机没有可用的网卡地址")
    with pytest.raises(ApiError) as exc:
        ds_service._assert_not_platform_db(_params(host=local[0]))
    assert exc.value.code == "DS-1002"


def test_no_platform_dsn_means_no_restriction(monkeypatch):
    monkeypatch.setattr(ds_service, "get_settings",
                        lambda: SimpleNamespace(db_dsn=None))
    ds_service._assert_not_platform_db(_params())


def test_production_default_allows_loopback_but_not_when_listed_internal():
    """install.sh 生成的默认白名单：回环放行；显式写进拒绝清单才拦。"""
    allow = {"DATASOURCE": ["192.168.0.0/16", "10.0.0.0/8",
                            "127.0.0.1/32", "::1/128"]}
    guard = EgressGuard(private_allow=allow, internal_hosts=[])
    assert guard.check_host("127.0.0.1", 54321, purpose="DATASOURCE").ips
    assert guard.check_host("localhost", 54321, purpose="DATASOURCE").ips

    strict = EgressGuard(private_allow=allow, internal_hosts=["127.0.0.1"])
    with pytest.raises(EgressDenied):
        strict.check_host("127.0.0.1", 54321, purpose="DATASOURCE")
