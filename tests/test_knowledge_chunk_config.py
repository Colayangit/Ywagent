"""知识分段配置（模式/分隔符/块大小）单元 + 集成测试（金仓实库；前缀 TESTCC）。

覆盖：
- normalize_chunk_config 默认值、模式大小写、非法模式/范围拒绝；
- GENERAL 平铺（无父段）与 PARENT_CHILD 父子段布局；
- 上传把配置写入 document_version.parse_meta_json；
- 失败态改配置：清空旧 chunk、状态转 INDEX_STALE、重新入队。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from backend.core.modules.knowledge.pipeline import (
    CHUNK_MODE_GENERAL,
    CHUNK_MODE_PARENT_CHILD,
    Section,
    chunk_options,
    chunk_sections,
    normalize_chunk_config,
)
from backend.shared.common.errors import ApiError

pytestmark = pytest.mark.usefixtures("kingbase_engine")


def test_chunk_options_are_chinese() -> None:
    opts = chunk_options()
    labels = {m["value"]: m["label"] for m in opts["modes"]}
    assert labels == {CHUNK_MODE_GENERAL: "通用分段",
                      CHUNK_MODE_PARENT_CHILD: "父子分段"}
    assert {p["value"] for p in opts["separator_presets"]} == {
        "PARAGRAPH", "LINE", "SENTENCE", "CUSTOM"}
    assert opts["defaults"]["mode"] == CHUNK_MODE_PARENT_CHILD


def test_normalize_defaults_and_case() -> None:
    raw = normalize_chunk_config({"mode": "general", "separator_preset": "line"})
    assert raw["mode"] == CHUNK_MODE_GENERAL
    assert raw["separator"] == "\n"
    assert raw["chunk_size"] == 128


@pytest.mark.parametrize("bad", [
    {"mode": "UNKNOWN"},
    {"separator_preset": "TAB"},
    {"chunk_size": 8},
    {"chunk_size": 5000},
    {"overlap": -1},
])
def test_normalize_rejects(bad: dict) -> None:
    with pytest.raises(ApiError) as err:
        normalize_chunk_config(bad)
    assert err.value.code == "COMMON-0422"


def test_general_mode_is_flat() -> None:
    section = Section(section_path="a", page_no=None, text="段落一。\n\n段落二。\n\n段落三。")
    drafts = chunk_sections([section], {
        "mode": CHUNK_MODE_GENERAL, "separator_preset": "PARAGRAPH",
        "chunk_size": 32, "overlap": 0,
    })
    assert len(drafts) == 1  # 三小段聚合为一块
    assert all(d.parent is None for d in drafts)


def test_general_mode_splits_long_text() -> None:
    section = Section(section_path="a", page_no=None, text="甲" * 300)
    drafts = chunk_sections([section], {
        "mode": CHUNK_MODE_GENERAL, "separator_preset": "PARAGRAPH",
        "chunk_size": 100, "overlap": 10,
    })
    assert len(drafts) > 1
    assert all(d.parent is None for d in drafts)
    assert max(len(d.content) for d in drafts) <= 100


def test_parent_child_layout() -> None:
    section = Section(section_path="a", page_no=None,
                      text="第一段内容。\n\n" + "第二段内容。" * 30)
    drafts = chunk_sections([section], {
        "mode": CHUNK_MODE_PARENT_CHILD, "separator_preset": "PARAGRAPH",
        "chunk_size": 64, "overlap": 0,
    })
    parents = [d for d in drafts if d.parent is None]
    children = [d for d in drafts if d.parent is not None]
    assert len(parents) == 1
    assert children and all(c.parent is parents[0] for c in children)


def _cleanup(session) -> None:
    for stmt in (
        "DELETE FROM chunk_term WHERE chunk_id IN (SELECT chunk_id FROM chunk "
        "WHERE document_version_id IN (SELECT doc_version_id FROM document_version "
        "WHERE created_by = 'pytest-cc'))",
        "DELETE FROM chunk WHERE document_version_id IN (SELECT doc_version_id "
        "FROM document_version WHERE created_by = 'pytest-cc')",
        "DELETE FROM knowledge_set_member WHERE document_version_id IN "
        "(SELECT doc_version_id FROM document_version WHERE created_by = 'pytest-cc')",
        "DELETE FROM job WHERE business_key IN (SELECT 'knowledge:' || doc_version_id "
        "FROM document_version WHERE created_by = 'pytest-cc')",
        "DELETE FROM document_version WHERE created_by = 'pytest-cc'",
        "DELETE FROM knowledge_document WHERE created_by = 'pytest-cc'",
    ):
        session.execute(text(stmt))
    session.commit()


def test_upload_persists_config_and_update_rechunks(sessionmaker_) -> None:
    from backend.core.modules.knowledge.service import KnowledgeService

    svc = KnowledgeService()
    s = sessionmaker_()
    suffix = uuid.uuid4().hex[:8]
    try:
        _cleanup(s)
        out = svc.upload_document(
            s, filename=f"TESTCC-{suffix}.md",
            data=("# 标题\n\n第一段。\n\n第二段。").encode(),
            created_by="pytest-cc",
            chunk_config={
                "mode": CHUNK_MODE_GENERAL, "separator_preset": "LINE",
                "chunk_size": 64, "overlap": 4,
            },
        )
        s.commit()
        vid = out["doc_version_id"]
        assert out["chunk_config"]["mode"] == CHUNK_MODE_GENERAL

        got = svc.get_chunk_config(s, vid)
        assert got["chunk_config"]["separator"] == "\n"
        assert got["chunk_config"]["chunk_size"] == 64
        assert got["chunk_total"] == 0

        # 模拟解析失败 → 允许改配置
        s.execute(text("UPDATE document_version SET status = 'FAILED' "
                       "WHERE doc_version_id = :i"), {"i": vid})
        s.execute(text(
            "INSERT INTO chunk (document_version_id, seq, content) "
            "VALUES (:i, 1, 'old')"), {"i": vid})
        s.commit()

        updated = svc.update_chunk_config(
            s, vid,
            {"mode": CHUNK_MODE_PARENT_CHILD, "separator_preset": "SENTENCE",
             "chunk_size": 128, "overlap": 0},
            created_by="pytest-cc",
        )
        s.commit()
        assert updated["status"] == "INDEX_STALE"
        assert updated["chunk_config"]["separator"] == "。"

        row = s.execute(text(
            "SELECT status, parse_meta_json FROM document_version "
            "WHERE doc_version_id = :i"), {"i": vid}).mappings().one()
        assert row["status"] == "INDEX_STALE"
        assert row["parse_meta_json"]["chunk_config"]["mode"] == CHUNK_MODE_PARENT_CHILD
        assert s.execute(text(
            "SELECT count(*) FROM chunk WHERE document_version_id = :i"),
            {"i": vid}).scalar_one() == 0
        assert s.execute(text(
            "SELECT count(*) FROM job WHERE business_key = :k"),
            {"k": f"knowledge:{vid}"}).scalar_one() >= 2
    finally:
        _cleanup(s)
        s.close()
