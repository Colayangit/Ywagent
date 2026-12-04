#!/usr/bin/env bash
# 探针安装（M0-PB-04，x86_64 部分）：非 root 运行 + systemd 托管 + ProtectSystem=strict。
# 用法（root）：
#   bash packaging/install.sh [--binary /path/to/ywprobe-x86_64] [--config /path/probe.yaml]
# ARM 麒麟：先在该架构实机构建 ywprobe-aarch64，再执行同一脚本；实机验收待办。
set -euo pipefail
cd "$(dirname "$0")"

BINARY="${BINARY:-../dist/ywprobe-$(uname -m)}"
CONFIG_SRC="${CONFIG_SRC:-probe.example.yaml}"
PREFIX="${PREFIX:-/usr/local/bin}"
CONF_DIR="${CONF_DIR:-/etc/ywprobe}"
STATE_DIR="${STATE_DIR:-/var/lib/ywprobe}"
SERVICE="${SERVICE:-ywprobe.service}"

while [ $# -gt 0 ]; do
    case "$1" in
        --binary) BINARY="$2"; shift 2 ;;
        --config) CONFIG_SRC="$2"; shift 2 ;;
        *) echo "unknown arg: $1" >&2; exit 2 ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "install.sh 需要 root" >&2
    exit 1
fi
if [ ! -f "${BINARY}" ]; then
    echo "探针二进制不存在: ${BINARY}（先执行 scripts/build_probe.sh）" >&2
    exit 1
fi

# 专用系统用户（非 root，无登录 shell）
if ! id -u ywprobe >/dev/null 2>&1; then
    useradd --system --home "${STATE_DIR}" --shell /usr/sbin/nologin ywprobe
fi

install -d -m 0755 "${CONF_DIR}"
install -d -o ywprobe -g ywprobe -m 0750 "${STATE_DIR}"
if [ ! -f "${CONF_DIR}/probe.yaml" ]; then
    install -m 0640 "${CONFIG_SRC}" "${CONF_DIR}/probe.yaml"
    echo "已写入样例配置 ${CONF_DIR}/probe.yaml，请替换平台地址/CA 后再启动"
else
    echo "保留既有配置 ${CONF_DIR}/probe.yaml"
fi

install -m 0755 "${BINARY}" "${PREFIX}/ywprobe"
install -m 0644 "${SERVICE}" "/etc/systemd/system/${SERVICE}"
systemctl daemon-reload
systemctl enable --now "${SERVICE}"

echo "安装完成：systemctl status ywprobe；首次注册执行 ywprobe --register；"
echo "验收：ywprobe --check（0=OK 1=DEGRADED 2=配置错误）"
