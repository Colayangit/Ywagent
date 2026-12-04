"""asset 域 Service（M1-AS-01；06 §9、方案 §4.2 资产映射）。

- resolve_asset：按 (source_type, external_key, environment) 唯一命中返回 asset_id；
  MULTI/ZERO → 写 asset_match_pending 待人工绑定并返回 None（方案 §4.2：
  多匹配及零匹配保留告警并提示人工确认）。
- register_asset：登记资产与跨源别名（UX(source_type, external_key, environment)）。

Router / 其他模块只经本类（AGENTS.md 原则 6）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from backend.core.modules.asset.models import (
    ASSET_TYPES,
    Asset,
    AssetAlias,
    AssetMatchPending,
)
from backend.shared.common.errors import ApiError
from backend.shared.common.ids import new_public_id
from backend.shared.common.timeutil import utcnow
from backend.shared.persistence.base import current_session, transactional


def _current() -> Any:
    session = current_session()
    if session is None:
        raise RuntimeError("AssetService 需在 @transactional 上下文中调用")
    return session


class AssetService:
    """资产登记与映射 Service。"""

    # ------------------------------------------------------------ 只读访问器
    def list_ids_by_scope(self, session: Any, *, environment: str | None = None,
                          business: str | None = None) -> list[int]:
        """按 scope（环境/业务）取启用资产 ID 清单（M3-06 缺席评估覆盖资产）。"""
        stmt = select(Asset.asset_id).where(Asset.status == "ACTIVE")
        if environment:
            stmt = stmt.where(Asset.environment == str(environment))
        if business:
            stmt = stmt.where(Asset.business == str(business))
        return [int(x) for x in session.execute(
            stmt.order_by(Asset.asset_id)).scalars().all()]

    def filter_active_ids(self, session: Any, asset_ids: list[int]) -> list[int]:
        """显式资产清单 ∩ ACTIVE（M4-05 风险指标 asset_scope 用）。"""
        ids = [int(a) for a in asset_ids if int(a) > 0]
        if not ids:
            return []
        rows = session.execute(
            select(Asset.asset_id)
            .where(Asset.asset_id.in_(ids), Asset.status == "ACTIVE")
            .order_by(Asset.asset_id)
        ).scalars().all()
        return [int(x) for x in rows]

    # ------------------------------------------------------------ 登记
    @transactional()
    def register_asset(
        self, asset_type: str, name: str, source_type: str, external_key: str, *,
        environment: str = "default", business: str | None = None,
        managed_by: str | None = None, located_in: str | None = None,
        aliases: list[str] | None = None, build_id: int | None = None,
        operator: str = "system",
    ) -> dict:
        """登记资产（asset_type 限首期六类，方案 §4.1）+ 跨源别名。"""
        session = _current()
        if asset_type not in ASSET_TYPES:
            raise ApiError("COMMON-0422", details={
                "field": "asset_type", "reason": f"not_in_first_six:{asset_type}"})
        existing = session.execute(
            select(Asset).where(
                Asset.source_type == source_type,
                Asset.external_key == external_key,
                Asset.environment == environment,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ApiError("COMMON-0409", details={
                "reason": "asset_already_exists",
                "asset_id": int(existing.asset_id)})
        asset = Asset(
            public_id=new_public_id(),
            asset_type=asset_type, name=name,
            environment=environment, business=business,
            source_type=source_type, external_key=external_key,
            status="ACTIVE", managed_by=managed_by, located_in=located_in,
            build_id=build_id,
            created_by=operator, updated_by=operator,
        )
        session.add(asset)
        session.flush()
        for alias in aliases or []:
            self._add_alias(session, int(asset.asset_id), alias, source_type, operator)
        return self._view(asset)

    @transactional()
    def add_alias(self, asset_id: int, alias: str, source_type: str, *,
                  operator: str = "system") -> dict:
        session = _current()
        if session.get(Asset, int(asset_id)) is None:
            raise ApiError("COMMON-0404", details={"asset_id": int(asset_id)})
        row = self._add_alias(session, int(asset_id), alias, source_type, operator)
        return {"alias_id": int(row.alias_id), "asset_id": int(asset_id),
                "alias": alias, "source_type": source_type}

    # ------------------------------------------------------------ 映射解析
    @transactional()
    def resolve_asset(self, source_type: str, external_key: str, *,
                      environment: str = "default", raw: dict | None = None,
                      operator: str = "system") -> int | None:
        """映射三分支（方案 §4.2）：唯一命中 → asset_id；MULTI/ZERO → pending + None。

        命中范围：资产外部唯一键 + 该 source_type 下登记的别名。
        """
        session = _current()
        hits: set[int] = set()
        direct = session.execute(
            select(Asset).where(
                Asset.source_type == source_type,
                Asset.external_key == external_key,
                Asset.environment == environment,
            )
        ).scalars().all()
        for a in direct:
            hits.add(int(a.asset_id))
        alias_rows = session.execute(
            select(AssetAlias).where(
                AssetAlias.source_type == source_type,
                AssetAlias.alias == external_key,
            )
        ).scalars().all()
        for row in alias_rows:
            asset = session.get(Asset, int(row.asset_id))
            if asset is not None and asset.environment == environment \
                    and asset.status == "ACTIVE":
                hits.add(int(asset.asset_id))

        if len(hits) == 1:
            return hits.pop()
        reason = "MULTI" if len(hits) > 1 else "ZERO"
        pending = AssetMatchPending(
            source_type=source_type, external_key=external_key,
            environment=environment, raw_json=raw, reason=reason,
            status="PENDING",
            created_by=operator, updated_by=operator,
        )
        session.add(pending)
        session.flush()
        return None

    @transactional()
    def bind_pending(self, pending_id: int, asset_id: int, *,
                     operator: str = "system") -> dict:
        """人工绑定待处理项（PENDING → RESOLVED，回填 resolved_asset_id）。"""
        session = _current()
        pending = session.get(AssetMatchPending, int(pending_id))
        if pending is None:
            raise ApiError("COMMON-0404", details={"pending_id": int(pending_id)})
        if pending.status != "PENDING":
            raise ApiError("COMMON-0409", details={
                "reason": f"status={pending.status}", "pending_id": int(pending_id)})
        if session.get(Asset, int(asset_id)) is None:
            raise ApiError("COMMON-0404", details={"asset_id": int(asset_id)})
        pending.status = "RESOLVED"
        pending.resolved_asset_id = int(asset_id)
        pending.updated_at = utcnow()
        pending.updated_by = operator
        return {"pending_id": int(pending_id), "status": "RESOLVED",
                "resolved_asset_id": int(asset_id)}

    @transactional()
    def list_pending(self) -> list[dict]:
        """待人工绑定列表（PENDING，方案 §4.2 人工确认队列）。"""
        session = _current()
        rows = session.execute(
            select(AssetMatchPending).where(AssetMatchPending.status == "PENDING")
            .order_by(AssetMatchPending.pending_id)
        ).scalars().all()
        return [{
            "pending_id": int(r.pending_id), "source_type": r.source_type,
            "external_key": r.external_key, "environment": r.environment,
            "reason": r.reason, "status": r.status,
            "resolved_asset_id": int(r.resolved_asset_id) if r.resolved_asset_id else None,
        } for r in rows]

    @transactional()
    def find_asset(self, source_type: str, external_key: str, *,
                   environment: str = "default") -> dict | None:
        """按映射唯一键直查资产（跨模块复用只经本公开方法）。"""
        session = _current()
        asset = session.execute(
            select(Asset).where(
                Asset.source_type == source_type,
                Asset.external_key == external_key,
                Asset.environment == environment,
            )
        ).scalar_one_or_none()
        return self._view(asset) if asset is not None else None

    # ------------------------------------------------------------ 内部
    @staticmethod
    def _add_alias(session: Any, asset_id: int, alias: str, source_type: str,
                   operator: str) -> AssetAlias:
        existing = session.execute(
            select(AssetAlias).where(
                AssetAlias.alias == alias, AssetAlias.source_type == source_type,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ApiError("COMMON-0409", details={
                "reason": "alias_exists", "alias": alias,
                "asset_id": int(existing.asset_id)})
        row = AssetAlias(
            asset_id=asset_id, alias=alias, source_type=source_type,
            created_by=operator, updated_by=operator,
        )
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def _view(asset: Asset) -> dict:
        return {
            "asset_id": int(asset.asset_id), "public_id": asset.public_id,
            "asset_type": asset.asset_type, "name": asset.name,
            "environment": asset.environment, "business": asset.business,
            "source_type": asset.source_type, "external_key": asset.external_key,
            "status": asset.status, "managed_by": asset.managed_by,
            "located_in": asset.located_in,
            "build_id": int(asset.build_id) if asset.build_id else None,
        }
