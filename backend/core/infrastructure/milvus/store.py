"""Milvus VectorStore 实现（02 §4.2 VectorStore 协议；standalone/Lite 同 SDK）。

集合按 embedding 模型建：embed_{config_id}（任务卡口径，02 §4.3 模型版本集合
emb_{model_config_id}_v{dim} 的 v1.4 简化：维度由首次入库向量决定并记录）。
字段（任务卡 M2-KN-02）：vec / id(chunk_id 主键) / doc_id / version_id / chunk_seq。
度量 COSINE。所有调用带超时；连接失败上抛 KnMilvusError，由调用方决定降级
（检索向量通道跳过；管道置 KN-1003/KN-1004）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

METRIC_COSINE = "COSINE"


class KnMilvusError(RuntimeError):
    """Milvus 连接/操作失败（调用方据此降级）。"""


@dataclass
class VectorRecord:
    """入库记录（字段名与集合 schema 一致）。"""

    chunk_id: int
    doc_id: int
    version_id: int
    chunk_seq: int
    vector: list[float]


@dataclass
class ScoredChunk:
    """检索命中（02 §4.2 ScoredChunk）。"""

    chunk_id: int
    version_id: int
    doc_id: int
    chunk_seq: int
    score: float


def _connect() -> Any:
    """惰性连接（settings/env 直读；进程内复用 connections）。"""
    import os

    from pymilvus import connections

    from backend.settings import get_settings

    uri = os.environ.get("OPS_MILVUS_URI") or get_settings().milvus_uri
    if not uri:
        raise KnMilvusError("OPS_MILVUS_URI 未配置")
    try:
        existing = connections.list_connections()
        if not any(alias == "default" and info for alias, info in existing):
            connections.connect(alias="default", uri=uri, timeout=10)
    except Exception as exc:
        raise KnMilvusError(f"Milvus 连接失败: {exc}") from exc
    return connections


class MilvusVectorStore:
    """VectorStore 协议的 Milvus 实现（pymilvus ORM 风格，standalone/Lite 同 SDK）。"""

    def __init__(self, collection: str) -> None:
        self.collection = collection

    # ---- 管理 ----
    def ensure_collection(self, dim: int) -> None:
        """集合不存在则建（字段 vec/id/doc_id/version_id/chunk_seq；COSINE）。"""
        from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, utility

        _connect()
        if utility.has_collection(self.collection, using="default"):
            return
        fields = [
            FieldSchema("id", DataType.INT64, is_primary=True),
            FieldSchema("vec", DataType.FLOAT_VECTOR, dim=dim),
            FieldSchema("doc_id", DataType.INT64),
            FieldSchema("version_id", DataType.INT64),
            FieldSchema("chunk_seq", DataType.INT64),
        ]
        schema = CollectionSchema(fields, description="knowledge chunk vectors")
        col = Collection(self.collection, schema, using="default")
        col.create_index(
            "vec",
            {"index_type": "HNSW", "metric_type": METRIC_COSINE,
             "params": {"M": 16, "efConstruction": 200}},
        )
        col.load()

    def collection_stats(self) -> dict:
        from pymilvus import Collection, utility

        _connect()
        if not utility.has_collection(self.collection, using="default"):
            return {"exists": False, "rows": 0}
        col = Collection(self.collection, using="default")
        return {"exists": True, "rows": col.num_entities}

    def drop_collection(self) -> None:
        from pymilvus import Collection, utility

        _connect()
        if utility.has_collection(self.collection, using="default"):
            Collection(self.collection, using="default").drop()

    # ---- 写 ----
    def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        from pymilvus import Collection

        self.ensure_collection(dim=len(records[0].vector))
        col = Collection(self.collection, using="default")
        col.upsert([
            [r.chunk_id for r in records],
            [r.vector for r in records],
            [r.doc_id for r in records],
            [r.version_id for r in records],
            [r.chunk_seq for r in records],
        ])
        col.flush()

    def delete_by_version(self, version_id: int) -> int:
        """按 version_id 删除（VECTOR_PURGE 异步清理）。"""
        from pymilvus import Collection, utility

        _connect()
        if not utility.has_collection(self.collection, using="default"):
            return 0
        col = Collection(self.collection, using="default")
        col.delete(f"version_id == {int(version_id)}")
        col.flush()
        return 0

    # ---- 读 ----
    def count_by_version(self, version_id: int) -> int:
        from pymilvus import Collection, utility

        _connect()
        if not utility.has_collection(self.collection, using="default", timeout=10):
            return 0
        collection = Collection(self.collection, using="default")
        collection.load(timeout=10)
        rows = collection.query(
            expr=f"version_id == {int(version_id)}", output_fields=["count(*)"],
            consistency_level="Strong", timeout=10,
        )
        return int(rows[0]["count(*)"])

    def search(
        self, vector: list[float], top_k: int, expr: str | None = None,
    ) -> list[ScoredChunk]:
        """向量检索（expr=权限过滤前置：version_id in [...]）。"""
        from pymilvus import Collection, utility

        _connect()
        if not utility.has_collection(self.collection, using="default"):
            return []
        col = Collection(self.collection, using="default")
        col.load()
        results = col.search(
            data=[vector],
            anns_field="vec",
            param={"metric_type": METRIC_COSINE, "params": {"ef": 96}},
            limit=top_k,
            expr=expr,
            output_fields=["doc_id", "version_id", "chunk_seq"],
        )
        hits: list[ScoredChunk] = []
        for row in (results[0] if results else []):
            ent = row.entity
            hits.append(ScoredChunk(
                chunk_id=int(row.id),
                version_id=int(ent.get("version_id")),
                doc_id=int(ent.get("doc_id")),
                chunk_seq=int(ent.get("chunk_seq")),
                score=float(row.score),
            ))
        return hits
