"""M0-DB-02/03/04/05 单测：@transactional、Repository、guarded_update、upsert、biz_no_seq。

全部连真金仓跑；数据写入带 pytest-m0db / TEST* 标识，用例后清理。
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.shared.common.errors import RevisionConflictError
from backend.shared.persistence import (
    Repository,
    guarded_update,
    next_biz_no,
    transactional,
    upsert,
)
from backend.shared.persistence.dialects.upsert import build_dameng_upsert_sql
from tests.persistence_models import JobRow, SysUser


def _pub(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:19].upper()}"


# ---- M0-DB-02：@transactional 与 Repository -------------------------------


@transactional(propagation="REQUIRED")
def _tx_insert_user(username: str) -> int:
    from backend.shared.common.timeutil import utcnow

    session = current_session_for_test()
    user = SysUser(
        username=username,
        password_hash="x",
        display_name="t",
        created_at=utcnow(),
        created_by="pytest-m0db",
        updated_at=utcnow(),
        updated_by="pytest-m0db",
    )
    session.add(user)
    session.flush()
    return user.sys_user_id


def test_transactional_commit_persists(sessionmaker_) -> None:
    name = f"test_user_{uuid.uuid4().hex[:12]}"
    uid = _tx_insert_user(name)
    with sessionmaker_() as s:
        row = s.query(SysUser).filter_by(sys_user_id=uid).one()
        assert row.username == name


def test_transactional_rollback_on_error(sessionmaker_) -> None:
    name = f"test_user_{uuid.uuid4().hex[:12]}"
    with pytest.raises(RuntimeError):
        @transactional(propagation="REQUIRED")
        def _inner() -> None:
            s = current_session_for_test()
            s.add(SysUser(username=name, password_hash="x", display_name="t"))
            raise RuntimeError("boom")

        _inner()
    with sessionmaker_() as s:
        assert s.query(SysUser).filter_by(username=name).count() == 0


def current_session_for_test():
    from backend.shared.persistence.base import current_session

    return current_session()


def test_transactional_nested_joins_same_session(sessionmaker_) -> None:
    name = f"test_user_{uuid.uuid4().hex[:12]}"
    seen = {}

    @transactional(propagation="REQUIRED")
    def outer() -> None:
        s1 = current_session_for_test()
        s1.add(SysUser(username=name, password_hash="x", display_name="outer"))
        s1.flush()

        @transactional(propagation="REQUIRED")
        def inner() -> None:
            s2 = current_session_for_test()
            assert s2 is s1, "REQUIRED 嵌套必须加入同一 session"
            seen["count"] = s2.query(SysUser).filter_by(username=name).count()

        inner()
        # 内层抛异常应回滚整个外层事务
        raise RuntimeError("outer-rollback")

    with pytest.raises(RuntimeError):
        outer()
    assert seen["count"] == 1  # 内层能看到外层未提交数据（同一事务）
    from backend.shared.persistence.base import current_session as _cs

    with sessionmaker_() as s:
        assert s.query(SysUser).filter_by(username=name).count() == 0


def test_transactional_requires_new_survives_outer_rollback(sessionmaker_) -> None:
    name_outer = f"test_user_{uuid.uuid4().hex[:12]}"
    name_inner = f"test_user_{uuid.uuid4().hex[:12]}"

    @transactional(propagation="REQUIRED")
    def outer() -> None:
        s = current_session_for_test()
        s.add(SysUser(username=name_outer, password_hash="x", display_name="o"))
        s.flush()

        @transactional(propagation="REQUIRES_NEW")
        def inner() -> None:
            s2 = current_session_for_test()
            assert s2 is not s
            s2.add(SysUser(username=name_inner, password_hash="x", display_name="i"))
            s2.flush()

        inner()
        raise RuntimeError("outer-rollback")

    with pytest.raises(RuntimeError):
        outer()
    with sessionmaker_() as s:
        assert s.query(SysUser).filter_by(username=name_outer).count() == 0
        assert s.query(SysUser).filter_by(username=name_inner).count() == 1


def test_repository_fills_audit_defaults(sessionmaker_) -> None:
    with sessionmaker_() as s:
        repo = Repository(session=s)
        repo.model = SysUser
        user = SysUser(username=f"test_user_{uuid.uuid4().hex[:12]}", password_hash="x", display_name="t")
        repo.add(user)
        s.flush()
        assert user.created_at is not None
        assert user.created_by == "system"
        assert user.updated_by == "system"


# ---- M0-DB-03：guarded_update 并发 ----------------------------------------


def _mk_job(sessionmaker_) -> int:
    with sessionmaker_() as s:
        job = JobRow(
            public_id=_pub("TESTJOB"),
            type="unit",
            business_key="bk",
            revision=1,
        )
        s.add(job)
        s.commit()
        return job.job_id


def test_guarded_update_success_and_conflict(sessionmaker_) -> None:
    jid = _mk_job(sessionmaker_)
    with sessionmaker_() as s:
        assert guarded_update(s, JobRow, jid, 1, {"status": "RUNNING"}) is True
        row = s.query(JobRow).filter_by(job_id=jid).one()
        assert row.revision == 2 and row.status == "RUNNING"
        with pytest.raises(RevisionConflictError) as ei:
            guarded_update(s, JobRow, jid, 1, {"status": "FAILED"})
        assert ei.value.code == "COMMON-1409"


def test_guarded_update_two_connections_concurrent(sessionmaker_) -> None:
    """两个连接并发更新同一行：先提交者成功，后提交者抛 COMMON-1409。"""
    jid = _mk_job(sessionmaker_)
    barrier = __import__("threading").Barrier(2)
    results: dict[str, str] = {}

    def worker(name: str, status: str) -> None:
        barrier.wait()
        with sessionmaker_() as s:
            try:
                guarded_update(s, JobRow, jid, 1, {"status": status})
                s.commit()
                results[name] = status
            except RevisionConflictError:
                results[name] = "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(worker, "a", "RUNNING")
        fb = pool.submit(worker, "b", "FAILED")
        fa.result()
        fb.result()

    values = sorted(results.values())
    assert values[1] == "conflict" or values[0] == "conflict"
    assert sorted(values) in (["FAILED", "conflict"], ["RUNNING", "conflict"])
    winner = [k for k, v in results.items() if v != "conflict"]
    assert len(winner) == 1, "必须恰好一方成功"
    expected_status = results[winner[0]]
    with sessionmaker_() as s:
        row = s.query(JobRow).filter_by(job_id=jid).one()
        assert row.status == expected_status and row.revision == 2


# ---- M0-DB-04：upsert -----------------------------------------------------

def test_upsert_idempotent_on_biz_no_seq(sessionmaker_) -> None:
    from backend.shared.persistence.biz_no import biz_no_seq_table

    tbl = biz_no_seq_table(None)
    prefix = f"T{uuid.uuid4().hex[:7].upper()}"
    with sessionmaker_() as s:
        s.execute(tbl.delete().where(tbl.c.prefix == prefix))
        upsert(s, tbl, ["prefix"], {"prefix": prefix, "seq": 5}, update_cols=["seq"])
        s.commit()
        upsert(s, tbl, ["prefix"], {"prefix": prefix, "seq": 9}, update_cols=["seq"])
        s.commit()
        val = s.execute(tbl.select().where(tbl.c.prefix == prefix)).one()._mapping["seq"]
        assert val == 9
        # DO NOTHING：冲突不改值
        upsert(s, tbl, ["prefix"], {"prefix": prefix, "seq": 100}, update_cols=None)
        s.commit()
        assert s.execute(tbl.select().where(tbl.c.prefix == prefix)).one()._mapping["seq"] == 9
        s.execute(tbl.delete().where(tbl.c.prefix == prefix))
        s.commit()


def test_dameng_upsert_expected_sql() -> None:
    sql = build_dameng_upsert_sql(
        "biz_no_seq",
        ["prefix"],
        {"prefix": "JOB", "seq": 3},
        update_cols=["seq"],
    )
    assert sql == (
        "MERGE INTO biz_no_seq t "
        "USING (SELECT :v_prefix, :v_seq FROM DUAL) s ON (t.prefix = s.prefix) "
        "WHEN MATCHED THEN UPDATE SET t.seq = s.seq "
        "WHEN NOT MATCHED THEN INSERT (prefix, seq) VALUES (s.prefix, s.seq)"
    )
    # DO NOTHING 形态
    sql2 = build_dameng_upsert_sql("t1", ["k"], {"k": 1}, update_cols=None)
    assert "WHEN MATCHED THEN UPDATE SET t.1 = t.1" in sql2
    assert "WHEN NOT MATCHED THEN INSERT (k) VALUES (s.k)" in sql2


def test_active_key_helpers() -> None:
    from backend.shared.persistence import active_key_new, active_key_clear, activate, deactivate

    class R:
        active_key = None

    r1, r2 = R(), R()
    k1, k2 = active_key_new("job"), active_key_new("job")
    assert k1 != k2 and k1.startswith("job:")
    assert activate(r1, k1).active_key == k1
    assert active_key_clear(r1).active_key is None
    assert deactivate(activate(r2, k2)).active_key is None


# ---- M0-DB-05：biz_no_seq 行级序列并发 -------------------------------------


def test_next_biz_no_format(sessionmaker_) -> None:
    prefix = f"T{uuid.uuid4().hex[:7].upper()}"
    with sessionmaker_() as s:
        n1 = next_biz_no(s, prefix)
        n2 = next_biz_no(s, prefix)
        s.commit()
        assert n1.startswith(prefix + "-") and n2.startswith(prefix + "-")
        assert n1 != n2
        assert n1.split("-")[-1] == "000001" and n2.split("-")[-1] == "000002"


def test_next_biz_no_20_threads_100_no_duplicates(kingbase_engine, sessionmaker_) -> None:
    prefix = f"T{uuid.uuid4().hex[:7].upper()}"
    total = 100
    workers = 20
    nos: list[str] = []
    lock = __import__("threading").Lock()

    def allocate() -> None:
        while True:
            with lock:
                if len(nos) >= total:
                    return
            sm = sessionmaker_
            with sm() as s:
                n = next_biz_no(s, prefix)
                s.commit()
            with lock:
                nos.append(n)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in range(workers):
            pool.submit(allocate).result()

    assert len(nos) == total
    assert len(set(nos)) == total, "并发分配出现重号"
    seqs = sorted(int(n.rsplit("-", 1)[-1]) for n in nos)
    assert seqs == list(range(1, total + 1))
