import sqlite3
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from ember_desk.ledger import check_startup, ledger, provision
from ember_protocol import ApprovedShift, Manifest


def approve(m: Manifest) -> ApprovedShift:
    return ApprovedShift(manifest=m, cloud_digest=m.digest, desk_digest=m.digest)


def test_explicit_startup(tmp_path: Path) -> None:
    p = tmp_path / "desk #1.db"
    m = Manifest.new(
        cloud_fingerprint="a" * 64,
        desk_fingerprint="b" * 64,
        rescue_id="R",
        walk_in_id="W",
    )
    a = approve(m)
    with pytest.raises(sqlite3.Error):
        check_startup(p, a)
    assert not p.exists()
    provision(p, a)
    original = p.read_bytes()
    check_startup(p, a)
    check_startup(p, a)
    # Model an existing ledger on a read-only volume even under a privileged runner.
    with (
        patch.object(
            sqlite3,
            "connect",
            return_value=sqlite3.connect(p.as_uri() + "?mode=ro", uri=True),
        ),
        pytest.raises(sqlite3.OperationalError, match="readonly"),
    ):
        check_startup(p, a)
    with pytest.raises(FileExistsError):
        provision(p, a)
    with pytest.raises(ValueError, match="mismatch"):
        check_startup(p, approve(replace(m, desk_fingerprint="c" * 64)))
    with pytest.raises(sqlite3.Error), ledger(p, a) as db:
        db.execute("DELETE FROM manifest")
    with pytest.raises(sqlite3.IntegrityError), ledger(p, a, write=True) as db:
        db.execute("INSERT INTO receipts VALUES('missing','token',1)")
    assert p.read_bytes() == original
    with ledger(p, a, write=True) as db:
        db.execute("PRAGMA user_version=2")
    with pytest.raises(ValueError, match="schema"):
        check_startup(p, a)
    with pytest.raises(OSError):
        provision(p / "invalid", a)
