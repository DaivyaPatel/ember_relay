from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest
from ember_desk.admission import Action, Desk
from ember_desk.ledger import ledger, provision
from ember_desk.outbox import Outbox
from ember_protocol import ApprovedShift, Manifest


def setup_desk(path: Path) -> tuple[Desk, Action, dict[str, object]]:
    m = Manifest.new(
        cloud_fingerprint="a" * 64,
        desk_fingerprint="b" * 64,
        rescue_id="R",
        walk_in_id="W",
    )
    active = ApprovedShift(manifest=m, cloud_digest=m.digest, desk_digest=m.digest)
    provision(path, active)
    ticket = "a" * 24
    with ledger(path, active, write=True) as db:
        db.execute("INSERT INTO visits VALUES(?,?,'R1',?)", (m.site, m.shift, ticket))
        db.execute("INSERT INTO receipts(ticket,token) VALUES(?,'sample')", (ticket,))
    d = Desk(path, active)
    return (
        d,
        Action("http://localhost:8765", d.local_token, True),
        dict(
            site=m.site,
            shift=m.shift,
            slot="R1",
            ticket=ticket,
            arrivedAt=500,
            state="ARRIVED",
        ),
    )


def test_shift_handover(tmp_path: Path) -> None:
    from ember_desk.handover import DispatchRecord, Summary, summarize

    desk, action, ack = setup_desk(tmp_path / "desk.db")
    digest = desk.active.manifest.digest
    issued = DispatchRecord(digest, "a" * 24, "ISSUED")
    arrived = DispatchRecord(digest, "a" * 24, "ARRIVED")
    assert summarize(issued) == Summary("issued", None, None, None, None, None)

    def report(record: DispatchRecord | None) -> Summary:
        return summarize(record, desk=desk, action=action)

    with pytest.raises(PermissionError):
        summarize(issued, desk=desk)
    with pytest.raises(ValueError):
        report(DispatchRecord("other", "a" * 24, "ISSUED"))
    assert report(None).dispatch == "unknown"
    assert report(issued) == Summary("issued", False, True, True, True, False)
    assert report(DispatchRecord(digest, "b" * 24, "ISSUED")).disputed
    desk.walk_in(action)
    assert report(arrived) == Summary("confirmed", True, True, True, True, False)
    box = Outbox(
        desk,
        Mock(side_effect=[(400, None), (200, ack), (200, dict(ack, reconciled=True))]),
    )
    box.retry(action)
    assert report(issued).disputed
    box.retry(action)
    assert report(arrived).reconciliation_due
    assert report(issued).disputed
    box.tick()
    assert report(arrived) == Summary("confirmed", True, True, False, False, False)
    assert "a" * 24 not in repr(report(arrived)) + repr(arrived)


def test_restart_and_retry(tmp_path: Path) -> None:
    d, a, ack = setup_desk(tmp_path / "shift.db")
    now = 1000
    send = Mock(
        side_effect=[
            TimeoutError(),
            (429, None),
            (503, None),
            (400, None),
            (403, None),
            (200, dict(ack, shift="wrong")),
            (200, ack),
            (200, dict(ack, reconciled=True)),
        ]
    )
    box = Outbox(d, send, lambda: now, lambda: 1)
    assert box.retry(a)["delivery"] == "transport"
    box = Outbox(Desk(d.path, d.active), send, lambda: now, lambda: 1)
    a = Action(a.origin, box.desk.local_token, True)
    for delay, expected in [(10, "throttled"), (20, "unavailable"), (40, "review")]:
        count = send.call_count
        now += delay - 1
        box.tick()
        assert send.call_count == count
        now += 1
        box.tick()
        assert box.state()["delivery"] == expected
    now += 50000
    box.tick()
    assert send.call_count == 4
    for expected in ("session", "review", "confirmed"):
        assert box.retry(a)["delivery"] == expected
    box.tick()
    assert box.state()["synced"] is True
    box.tick()
    assert send.call_count == 8
    with ledger(d.path, d.active) as db:
        assert db.execute("SELECT pending,token FROM receipts").fetchone() == (
            0,
            "sample",
        )
    with pytest.raises(PermissionError):
        box.retry(Action(a.origin, a.token))


def test_slow_upload(tmp_path: Path) -> None:
    d, a, ack = setup_desk(tmp_path / "shift.db")
    waiting, release = Event(), Event()

    def send(path: str, data: dict[str, str]) -> tuple[int, object]:
        if not waiting.is_set():
            waiting.set()
            assert release.wait(10)
            return 503, None
        return 200, ack

    box = Outbox(d, send)
    with ThreadPoolExecutor(1) as pool:
        slow = pool.submit(box.tick)
        try:
            assert waiting.wait(5)
            assert d.walk_in(a) == "recorded"
            assert box.retry(a)["delivery"] == "confirmed"
        finally:
            release.set()
        slow.result()
    assert box.state()["delivery"] == "confirmed"


def test_outage_bound(tmp_path: Path) -> None:
    d, _, _ = setup_desk(tmp_path / "shift.db")
    send = Mock(side_effect=TimeoutError)
    now = 1000
    box = Outbox(d, send, lambda: now, lambda: 0)
    for _ in range(720):
        now += 5
        box.tick()
    assert 6 < send.call_count < 16
