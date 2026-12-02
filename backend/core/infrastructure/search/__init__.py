"""分词与精确项抽取（KeywordChannel / ExactChannel 共用，02 §4.3）。

- jieba 预分词：入库写 chunk.lexemes（空格分隔），查询侧同词典分词。
- 精确项正则（登记集，02 §4.3 ExactChannel）：错误码 / IPv4 / 版本号。
"""

from __future__ import annotations

import re

# 精确项抽取正则集（登记于 02 §4.3；查询侧用同一集合）
ERROR_CODE_RE = re.compile(r"\b[A-Z]{2,}[-_]\d{2,}\b")
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")

_TERM_KINDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (ERROR_CODE_RE, "ERROR_CODE"),
    (IPV4_RE, "IP"),
    (VERSION_RE, "VERSION"),
)


def tokenize(text: str) -> list[str]:
    """jieba 分词（去空白与单字符标点；小写化拉丁词）。"""
    import jieba

    jieba.setLogLevel(60)  # 静默初始化日志
    out: list[str] = []
    for tok in jieba.lcut(text or ""):
        tok = tok.strip()
        if not tok or re.fullmatch(r"[\s\W_]+", tok):
            continue
        out.append(tok.lower())
    return out


def lexemes_text(text: str) -> str:
    """chunk.lexemes 预分词列文本（空格分隔；02 §4.3 KeywordChannel）。"""
    return " ".join(tokenize(text))


def extract_exact_terms(text: str) -> list[tuple[str, str]]:
    """抽取精确项 → [(term, term_kind)]（去重保序）。"""
    seen: dict[str, str] = {}
    for pat, kind in _TERM_KINDS:
        for m in pat.finditer(text or ""):
            term = m.group(0).upper() if kind == "ERROR_CODE" else m.group(0)
            seen.setdefault(term, kind)
    return list(seen.items())
