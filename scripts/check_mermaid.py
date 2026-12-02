#!/usr/bin/env python3
"""Mermaid 图校验（M0-CI-05）。

提取 docs/开发文档 目录（根目录 开发文档/开发文档/）全部 md 中 ```mermaid
代码块，统计数量并做基本语法配对检查（节点方括号/圆括号/花括号、subgraph/end、
引号配对）。不强制安装 mermaid-cli；真实渲染校验列为 TODO。
输出统计与明显语法错误清单；退出码非 0 表示发现明显语法错误。

运行：python scripts/check_mermaid.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_DIRS = [ROOT / "开发文档" / "开发文档"]

MERMAID_BLOCK_RE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL)

# TODO(M0-CI-05 后续): 安装 mermaid-cli（npx @mermaid-js/mermaid-cli）对每块
# 执行 mmdc -i block.mmd -o block.svg 做真渲染校验；当前为静态配对检查。
RENDER_TODO = "mermaid-cli 真渲染校验（TODO）"


def _unbalanced(text: str, open_ch: str, close_ch: str, ctx: str) -> str | None:
    """忽略引号与注释内字符后的括号配对检查。"""
    quote = ""
    count = 0
    for ch in text:
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch == open_ch:
            count += 1
        elif ch == close_ch:
            count -= 1
            if count < 0:
                return f"多余的 {close_ch}（{ctx}）"
    if count != 0:
        return f"括号不配对 {open_ch}{close_ch}（差 {count}，{ctx}）"
    return None


def check_block(block: str, ctx: str) -> list[str]:
    errors: list[str] = []
    stripped = re.sub(r"%%.*", "", block)  # 去注释
    stripped = re.sub(r'"[^"]*"|\'[^\']*\'', '""', stripped)  # 引号内容剔除
    # 方括号 / 圆括号 / 花括号配对（花括号仅统计 {{}} 决策外的单层）
    for oc, cc in (("[", "]"), ("(", ")")):
        err = _unbalanced(stripped, oc, cc, ctx)
        if err:
            errors.append(err)
    if stripped.count("{") != stripped.count("}"):
        errors.append(f"花括号不配对（{ctx}）")
    # 块级关键字（subgraph / alt / opt / loop / par / break / critical / rect）
    # 均以 end 闭合：sequenceDiagram 的 alt/loop 与 flowchart 的 subgraph 同规则
    lines = [ln.strip() for ln in stripped.splitlines()]
    depth = 0
    for ln in lines:
        if re.match(r"(subgraph|alt|opt|loop|par|break|critical|rect)\b", ln):
            depth += 1
        elif ln == "end":
            depth -= 1
            if depth < 0:
                errors.append(f"多余的 end（{ctx}）")
                depth = 0
    if depth != 0:
        errors.append(f"subgraph 未闭合（差 {depth}，{ctx}）")
    return errors


def main() -> int:
    all_errors: list[str] = []
    total_blocks = 0
    files_scanned = 0
    for doc_dir in DOC_DIRS:
        if not doc_dir.is_dir():
            continue
        for md in sorted(doc_dir.rglob("*.md")):
            files_scanned += 1
            blocks = MERMAID_BLOCK_RE.findall(md.read_text(encoding="utf-8"))
            for i, block in enumerate(blocks, 1):
                total_blocks += 1
                ctx = f"{md.relative_to(ROOT)}#{i}"
                all_errors.extend(check_block(block, ctx))
    print(f"[check_mermaid] 扫描文件 {files_scanned} 个，mermaid 代码块 {total_blocks} 块。"
          f"（{RENDER_TODO}）")
    if all_errors:
        print(f"[check_mermaid] 发现 {len(all_errors)} 处明显语法问题：")
        for e in all_errors:
            print(f"  - {e}")
        return 1
    print("[check_mermaid] 基本语法配对检查通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
