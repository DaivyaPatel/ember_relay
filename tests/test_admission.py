from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from ember_desk.admission import Action, Desk
from ember_desk.ledger import ledger, provision
from ember_protocol import ApprovedShift, Manifest


def test_local_only(tmp_path: Path) -> None:
    m = Manifest.new(
        cloud_fingerprint="a" * 64,
        desk_fingerprint="b" * 64,
        rescue_id="R",
        walk_in_id="W",
    )
    a = ApprovedShift(manifest=m, desk_digest=m.digest, cloud_digest=m.digest)
    p = tmp_path / "shift.db"
    provision(p, a)
    now = 0
    desk = Desk(p, a, clock=lambda: now)
    action = Action("http://localhost:8765", desk.local_token, True)
    for bad in (
        replace(action, origin="https://example.org"),
        replace(action, token=""),
        replace(action, confirmed=False),
    ):
        with pytest.raises(PermissionError):
            desk.walk_in(bad)
    now = 7199
    assert desk.walk_in_available(action)
    now = 7200
    with pytest.raises(PermissionError):
        desk.walk_in(action)
    desk = Desk(p, a)
    with pytest.raises(PermissionError):
        desk.walk_in(action)
    action = replace(action, token=desk.local_token)
    assert desk.walk_in_available(action)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(desk.walk_in, [action] * 8))
    assert results.count("recorded") == 1 and results.count("occupied") == 7
    assert not desk.walk_in_available(action)
    assert desk.walk_in(action) == "occupied"
    with ledger(p, a) as db:
        assert db.execute("SELECT slot,ticket FROM visits").fetchall() == [("W1", None)]
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone() == (0,)
