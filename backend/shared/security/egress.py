"""EgressGuard：平台主动出站连接统一收口（backend/shared/security/egress.py；02 §11）。

覆盖：数据源连接、工单 HTTP 适配器（M4）、model_provider.base_url、
Wiki 同步（M3）、通知通道。规则（02 §11，六条）：
1. 先 DNS 解析，再对解析出的每一个 IP 校验；建连用解析 IP（防 DNS rebinding），
   Host 头保留原域名。
2. 默认拒绝：回环/链路本地（云元数据）/0.0.0.0/8/组播 + 平台内部组件地址端口
   （主库、Redis、Neo4j、MinIO、Milvus，从配置读取）。
3. 私网段默认拒绝，按 purpose 允许列表放行（如数据源网段）。
4. 禁止跟随重定向；3xx 视为失败。
5. 只允许 http/https。
6. 被拒返回 DS-1002（数据源域）；test_connection 对外统一"目标不可达或不被允许"，
   不区分端口关闭与被拒；详细原因只进审计日志。
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass, field
from urllib.parse import urlparse

DENY_NETS: tuple[ipaddress._BaseNetwork, ...] = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8", "::1/128",            # 回环
        "169.254.0.0/16", "fe80::/10",       # 链路本地（含云元数据 169.254.169.254）
        "0.0.0.0/8",
        "224.0.0.0/4", "ff00::/8",           # 组播
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",  # 私网（规则3）
    )
)

ALLOWED_SCHEMES = ("http", "https")


@dataclass(frozen=True)
class ResolvedTarget:
    """check_url 结果：解析出的全部 IP（建连按此逐一尝试）。"""

    host: str
    port: int
    scheme: str
    ips: tuple[str, ...]
    purpose: str
    allow_private: bool = field(default=False)


class EgressDenied(Exception):
    """出站被拒（02 §11 规则 6）：对外统一文案，详细原因仅审计日志。"""

    def __init__(self, reason: str) -> None:
        super().__init__("目标不可达或不被允许")
        self.reason = reason  # 仅进审计日志，不外漏


class EgressGuard:
    """骨架实现：check_url / client 两入口；purpose 允许列表从配置注入。

    【骨架已知偏差 · M0 登记】规则 1 的"建连用解析 IP（防 DNS rebinding）"尚未实现：
    _PinnedTransport 仅在请求前复检 URL，实际建连仍由 httpx 再次解析（TOCTOU 窗口）。
    ResolvedTarget.ips 已返回解析结果，M2 数据源接入前补齐 IP pin；在此之前
    内网部署（DNS 可信、无攻击者控制的权威解析）下风险可控。
    另：internal 组件校验当前按 hostname 串匹配，IP 字面量直写需在规则落地时
    改为 getaddrinfo→IP 集合比对，并补端口白名单（02 §11 规则 2）。
    """

    def __init__(self, private_allow: dict[str, list[str]] | None = None,
                 internal_hosts: list[str] | None = None) -> None:
        self._private_allow = {p: [ipaddress.ip_network(n) for n in nets]
                               for p, nets in (private_allow or {}).items()}
        self._internal = set(internal_hosts or [])

    def check_url(self, url: str, *, purpose: str) -> ResolvedTarget:
        """保存配置时与每次建连前调用；任一解析 IP 被拒则整体拒绝。"""
        parsed = urlparse(url)
        if parsed.scheme not in ALLOWED_SCHEMES:
            raise EgressDenied(f"scheme not allowed: {parsed.scheme}")
        host = parsed.hostname or ""
        if not host or host in self._internal:
            raise EgressDenied("internal component address")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise EgressDenied(f"dns resolve failed: {exc}") from exc
        ips: list[str] = []
        allow_nets = self._private_allow.get(purpose, [])
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if self._denied(ip, purpose):
                raise EgressDenied(f"address denied: {ip}")
            # P1-1 修复：未被拒绝的 IP（含公网）一律放行入列；
            # purpose 允许网段仅用于放行私网目标（规则 3），不得反向缩小公网白名单。
            if str(ip) not in ips:
                ips.append(str(ip))
        if not ips:
            raise EgressDenied("no address resolved")
        return ResolvedTarget(host=host, port=port, scheme=parsed.scheme,
                              ips=tuple(ips), purpose=purpose,
                              allow_private=bool(allow_nets))

    def client(self, purpose: str, timeout_s: float):  # noqa: ANN201
        """已挂 transport 钩子的 httpx.Client（follow_redirects=False，规则 4）。"""
        import httpx  # 延迟导入：探针/worker 无出网需求时不加载

        guard = self

        class _PinnedTransport(httpx.HTTPTransport):
            def handle_request(self, request):  # noqa: ANN001, ANN202
                guard.check_url(str(request.url), purpose=purpose)
                return super().handle_request(request)

        return httpx.Client(timeout=timeout_s, follow_redirects=False,
                            transport=_PinnedTransport())

    def async_client(self, purpose: str, timeout_s: float):  # noqa: ANN201
        """异步门面 httpx.AsyncClient（M0-MG-02 补齐）：同一 check_url 复检钩子，
        follow_redirects=False（规则 4）。供 model_gateway 异步门面等使用。"""
        import httpx  # 延迟导入：探针/worker 无出网需求时不加载

        guard = self

        class _PinnedAsyncTransport(httpx.AsyncHTTPTransport):
            async def handle_async_request(self, request):  # noqa: ANN001, ANN202
                guard.check_url(str(request.url), purpose=purpose)
                return await super().handle_async_request(request)

        return httpx.AsyncClient(timeout=timeout_s, follow_redirects=False,
                                 transport=_PinnedAsyncTransport())

    def _denied(self, ip: ipaddress._BaseAddress, purpose: str) -> bool:
        if any(ip in net for net in self._private_allow.get(purpose, [])):
            return False  # purpose 允许列表优先于私网默认拒绝（规则 3）
        return any(ip in net for net in DENY_NETS)
