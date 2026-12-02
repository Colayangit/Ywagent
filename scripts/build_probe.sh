#!/usr/bin/env bash
# probe 打包（M0-PB-01/04，03 §10.2）：PyInstaller --onefile。
# x86_64 在本机构建；aarch64（麒麟）应在 ARM 实机构建（登记为待办），
# 本脚本在 x86_64 上检测 binfmt/qemu 可用性，不可用则 SKIP 并说明。
set -euo pipefail
cd "$(dirname "$0")/../probe"

OUT="dist"
mkdir -p "${OUT}"

ARCH="$(uname -m)"

build_onefile() {
    local target_arch="$1"
    # launcher 入口：直接打包 ywprobe/__main__.py 会丢失包上下文（相对导入失败）
    echo "from ywprobe.__main__ import main
raise SystemExit(main())" > run_probe_build.py
    python -m PyInstaller --onefile --name "ywprobe-${target_arch}" \
        --paths . --clean --noconfirm run_probe_build.py
    rm -f run_probe_build.py
    rm -rf build "ywprobe-${target_arch}.spec"
    mv "dist/ywprobe-${target_arch}" "${OUT}/ywprobe-${target_arch}" 2>/dev/null \
        || mv "dist/ywprobe-${target_arch}.exe" "${OUT}/ywprobe-${target_arch}.exe"
}

summarize() {
    ( cd "${OUT}" && sha256sum ywprobe* > SHA256SUMS )
    echo "== SHA256SUMS ==" && cat "${OUT}/SHA256SUMS"
}

case "${ARCH}" in
    x86_64)
        build_onefile "x86_64"
        # aarch64 分支：仅当 binfmt_misc + qemu-aarch64 静态解释器就绪时才尝试交叉构建；
        # 否则输出 SKIP（ARM 实机构建登记为待办，见 docs 开发清单 M0-PB-04）。
        if [ -f /proc/sys/fs/binfmt_misc/status ] && \
           command -v qemu-aarch64-static >/dev/null 2>&1 && \
           grep -q aarch64 /proc/sys/fs/binfmt_misc/status 2>/dev/null; then
            echo "binfmt/qemu-aarch64 可用，尝试 aarch64 构建"
            build_onefile "aarch64" || echo "WARN: aarch64 构建失败，请在 ARM 实机构建"
        else
            echo "SKIP: aarch64 构建需要 ARM 实机或在 x86_64 上启用 binfmt_misc + qemu-aarch64-static。"
            echo "待办（M0-PB-04）：在麒麟 aarch64 实机上执行本脚本，产出 ywprobe-aarch64。"
        fi
        summarize
        ;;
    aarch64)
        build_onefile "aarch64"
        summarize
        ;;
    *)
        echo "SKIP: 当前架构 ${ARCH} 无构建分支，仅支持 x86_64 / aarch64。" >&2
        exit 1
        ;;
esac
echo "built: ${OUT}/ywprobe-*"
