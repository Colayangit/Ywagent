"""配置加载与校验：/etc/ywprobe/probe.yaml（03 §10.2）。"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass, field

import yaml

DEFAULT_CONFIG_PATH = "/etc/ywprobe/probe.yaml"
CREDENTIAL_PATH = "/var/lib/ywprobe/credential"


class ConfigError(Exception):
    """配置不合法（--check 输出原因，退出码 2）。"""


@dataclass
class Config:
    platform_base_url: str          # 平台地址（HTTPS）
    ca_file: str | None             # 平台 CA（自签时必填）
    collect_interval_s: int = 30    # 采集周期
    heartbeat_interval_s: int = 30  # 心跳周期
    buffer_max_rows: int = 10000    # 缓冲上限（03 §10.2：10000 条/500MB 可配）
    buffer_max_bytes: int = 500 * 1024 * 1024
    metrics: dict = field(default_factory=dict)   # 采集项与阈值（cpu/mem/disk/...）
    log_keywords: list[str] = field(default_factory=list)  # 可选日志关键字
    raw: dict = field(default_factory=dict)


def load_config(path: str = DEFAULT_CONFIG_PATH) -> Config:
    """读取并校验配置；不合法抛 ConfigError。"""
    p = pathlib.Path(path)
    if not p.is_file():
        raise ConfigError(f"配置文件不存在: {path}")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML 解析失败: {exc}") from exc
    base = str(data.get("platform_base_url", ""))
    if not base.startswith("https://"):
        raise ConfigError("platform_base_url 必须为 https://（校验平台证书）")
    ca = data.get("ca_file")
    if ca and not pathlib.Path(ca).is_file():
        raise ConfigError(f"ca_file 不存在: {ca}")
    interval = int(data.get("collect_interval_s", 30))
    if interval <= 0:
        raise ConfigError("collect_interval_s 必须 > 0")
    cfg = Config(
        platform_base_url=base.rstrip("/"),
        ca_file=ca,
        collect_interval_s=interval,
        heartbeat_interval_s=int(data.get("heartbeat_interval_s", 30)),
        buffer_max_rows=int(data.get("buffer_max_rows", 10000)),
        buffer_max_bytes=int(data.get("buffer_max_bytes", 500 * 1024 * 1024)),
        metrics=dict(data.get("metrics") or {}),
        log_keywords=[str(k) for k in (data.get("log_keywords") or [])],
        raw=data,
    )
    return cfg
