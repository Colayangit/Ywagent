#!/usr/bin/env bash
# PyInstaller --onefile 构建（03 §10.2）：x86_64 与 aarch64 各自在对应架构上执行本脚本。
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="$(uname -m)"           # x86_64 | aarch64（麒麟在 ARM 机器上构建）
OUT="dist/${ARCH}"
mkdir -p "${OUT}"

python -m PyInstaller --onefile --name "ywprobe-${ARCH}" \
    --clean --noconfirm \
    ywprobe/__main__.py

mv "dist/ywprobe-${ARCH}" "${OUT}/ywprobe-${ARCH}"
# 制品带 sha256 清单（03 §10.2）
( cd "${OUT}" && sha256sum "ywprobe-${ARCH}" > "ywprobe-${ARCH}.sha256" )
echo "built: ${OUT}/ywprobe-${ARCH}"
cat "${OUT}/ywprobe-${ARCH}.sha256"
