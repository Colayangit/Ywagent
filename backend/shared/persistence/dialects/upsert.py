"""方言层 UPSERT（M0-DB-04，06 §1.1 R2）。

业务代码只调 `upsert(session, table, conflict_cols, values, update_cols)`：
- 金仓（PG 兼容）：`INSERT ... ON CONFLICT (conflict_cols) DO UPDATE SET ... / DO NOTHING`。
- 达梦：仅提供 `build_dameng_upsert_sql` 生成 `MERGE INTO ... USING (SELECT ... FROM DUAL)`
  语句（单测字符串对照用，运行时不连库；正式适配登记于 M0-DB-07）。
- 可空激活键场景：唯一索引建在 (业务键, active_key) 上，激活行写 `active_key_new()`，
  终态行 `active_key_clear()` 置 NULL，多行 NULL 不互相阻挡（06 §1.1 R1）。
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence


def _table_name(table: Any) -> str:
    from sqlalchemy import Table

    if isinstance(table, Table):
        return table.name
    return table.__tablename__  # type: ignore[attr-defined]


def upsert(
    session: Any,
    table: Any,
    conflict_cols: Sequence[str],
    values: dict[str, Any],
    update_cols: Iterable[str] | None = None,
) -> Any:
    """方言 UPSERT。update_cols=None → 冲突时 DO NOTHING；否则按列 DO UPDATE。"""
    from sqlalchemy import inspect as sa_inspect

    bind = session.get_bind()
    dialect_name = bind.dialect.name
    name = _table_name(table)
    if isinstance(table, type):
        target = sa_inspect(table).selectable
    else:
        target = table

    if dialect_name in ("kingbase", "postgresql"):
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(target).values(**values)
        if update_cols is None:
            stmt = stmt.on_conflict_do_nothing(index_elements=list(conflict_cols))
        else:
            cols = list(update_cols)
            stmt = stmt.on_conflict_do_update(
                index_elements=list(conflict_cols),
                set_={c: stmt.excluded[c] for c in cols},
            )
        session.execute(stmt)
        return name

    raise NotImplementedError(
        f"方言 {dialect_name} 的 upsert 运行时实现未启用（达梦路线登记于 M0-DB-07，"
        "语句形态见 build_dameng_upsert_sql）"
    )


def build_dameng_upsert_sql(
    table_name: str,
    conflict_cols: Sequence[str],
    values: dict[str, Any],
    update_cols: Iterable[str] | None = None,
) -> str:
    """达梦 MERGE 语句形态（M0-DB-07 适配前的对照基准，单测字符串比对用）。

    MERGE INTO {t} t USING (SELECT :v1 AS c1, :v2 AS c2 FROM DUAL) s
      ON (t.k1 = s.k1 AND t.k2 = s.k2)
      WHEN MATCHED THEN UPDATE SET t.u1 = s.u1, ...
      WHEN NOT MATCHED THEN INSERT (c1, c2, ...) VALUES (s.c1, s.c2, ...)
    """
    cols = list(values.keys())
    conflict = list(conflict_cols)
    binds = ", ".join(f":v_{c}" for c in cols)
    on = " AND ".join(f"t.{k} = s.{k}" for k in conflict)
    insert_cols = ", ".join(cols)
    insert_vals = ", ".join(f"s.{c}" for c in cols)
    not_matched = f"WHEN NOT MATCHED THEN INSERT ({insert_cols}) VALUES ({insert_vals})"
    if update_cols is None:
        matched = "WHEN MATCHED THEN UPDATE SET t.1 = t.1"  # 达梦 MERGE 必须带 MATCHED 分支时的 no-op 写法
    else:
        sets = ", ".join(f"t.{c} = s.{c}" for c in update_cols)
        matched = f"WHEN MATCHED THEN UPDATE SET {sets}"
    return (
        f"MERGE INTO {table_name} t "
        f"USING (SELECT {binds} FROM DUAL) s ON ({on}) "
        f"{matched} {not_matched}"
    )
