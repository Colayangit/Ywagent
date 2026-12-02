# ywprobe（YW Agent Python 探针）

独立制品：**不 import `backend`**；依赖白名单仅 `psutil`、`httpx`、`PyYAML`（03 §10.2）。

## 命令行

```text
ywprobe --config /etc/ywprobe/probe.yaml   # 指定配置（默认 DEFAULT_CONFIG_PATH）
ywprobe --check                             # 自检：配置 / 凭证 / 连通性 / 缓冲状态，退出码 0=OK 1=DEGRADED 2=配置错误
ywprobe --version                           # 输出版本号（如 ywprobe 0.1.0）后退出
ywprobe --once                              # 跑一轮采集后退出（调试用）
```

`--check` 输出示例：

```text
config: https://ops.example.com ca=(系统信任库) collect=15s heartbeat=60s
credential: 已配置
connectivity: OK（clock_skew_s=0）
buffer: pending=0 dropped=0
overall: OK
```

## 构建（scripts/build_probe.sh）

```bash
bash scripts/build_probe.sh     # PyInstaller --onefile
```

- x86_64：本机构建，产出 `probe/dist/ywprobe-x86_64`；
- aarch64（麒麟）：须在 ARM 实机构建（M0-PB-04 待办）。x86_64 上脚本检测
  binfmt_misc + qemu-aarch64-static，未启用则输出 `SKIP` 说明；
- 制品 sha256 清单：`probe/dist/SHA256SUMS`。

systemd 托管（非 root）见 `probe/packaging/ywprobe.service`，配置样例见
`probe/packaging/probe.example.yaml`。

## 测试

```bash
python -m pytest probe/tests/ -q
```
