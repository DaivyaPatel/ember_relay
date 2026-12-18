import os
import sqlite3
import time
from contextlib import closing
from functools import partial
from pathlib import Path

import pytest

from tools.fixtures import trial
from tools.race import Outcome, race


def _rows(path: Path) -> list[tuple[int]]:
    with closing(sqlite3.connect(path, timeout=1)) as db:
        return db.execute("SELECT actor FROM attempts ORDER BY actor").fetchall()


def _claim(path: Path, index: int) -> Outcome:
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        changed = db.execute(
            "INSERT INTO attempts VALUES ('R1', ?) ON CONFLICT(slot) DO NOTHING",
            (index,),
        ).rowcount
        return Outcome.SUCCESS if changed else Outcome.CONFLICT


def _fail_setup(index: int) -> None:
    if index == 2:
        raise RuntimeError("Synthetic setup failure")


def _crash(index: int) -> Outcome:
    os._exit(23)


def test_abrupt_exit_accounts_for_every_worker() -> None:
    report = race(4, _crash, lambda: ())
    assert report.failed and report.exitcode == 23
    assert not report.deadline_reached
    assert report.outcomes == (Outcome.ERROR,) * 4


def _stall_after_commit(path: Path, index: int) -> Outcome:
    if index == 0:
        _claim(path, index)
        time.sleep(30)
    if index == 1:
        raise TimeoutError
    if index == 2:
        raise OSError
    return Outcome.DUPLICATE


def _initialize(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE attempts (slot TEXT PRIMARY KEY, actor INTEGER)")


def test_broken_barrier_then_fresh_race(tmp_path: Path) -> None:
    with trial("same", root=tmp_path, mode="test") as case:
        _initialize(case.cloud)
        failed = race(
            8,
            partial(_claim, case.cloud),
            partial(_rows, case.cloud),
            prepare=_fail_setup,
            timeout=10,
        )
        assert failed.failed and not failed.deadline_reached
        assert failed.elapsed < 10
        assert failed.outcomes[2] == Outcome.ERROR
        assert failed.outcomes.count(Outcome.ABORTED) == 7
        assert failed.rows == []
    assert not list(tmp_path.iterdir())
    with trial("same", root=tmp_path, mode="test") as case:
        _initialize(case.cloud)
        report = race(32, partial(_claim, case.cloud), partial(_rows, case.cloud))
        assert not report.failed
        assert report.outcomes.count(Outcome.SUCCESS) == 1
        assert report.outcomes.count(Outcome.CONFLICT) == 31
        assert report.rows == [(report.outcomes.index(Outcome.SUCCESS),)]


def test_deadline_preserves_completed_results_and_committed_rows(
    tmp_path: Path,
) -> None:
    with trial("timeout", root=tmp_path, mode="test") as case:
        _initialize(case.cloud)
        report = race(
            4,
            partial(_stall_after_commit, case.cloud),
            partial(_rows, case.cloud),
            timeout=4,
        )
        assert report.failed and report.deadline_reached
        assert report.elapsed < 12
        assert report.outcomes == (
            Outcome.TIMEOUT,
            Outcome.TIMEOUT,
            Outcome.ERROR,
            Outcome.DUPLICATE,
        )
        assert report.rows == [(0,)]
        assert _claim(case.cloud, 5) == Outcome.CONFLICT
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("count", "timeout"), [(0, 1), (2, -1), (1, float("nan")), (1, float("inf"))]
)
def test_invalid_parameters(count: int, timeout: float, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        race(count, partial(_claim, tmp_path), list, timeout=timeout)
