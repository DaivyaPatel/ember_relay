import base64
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tools.fixtures import VECTORS, Clock, trial


def test_repeatable_business_fields(tmp_path: Path) -> None:
    with (
        trial("thermal-01", root=tmp_path, mode="test") as first,
        trial("thermal-01", root=tmp_path, mode="test") as second,
        trial("thermal-02", root=tmp_path, mode="test") as other,
    ):
        assert first.manifest == second.manifest
        assert first.manifest.digest != other.manifest.digest
        assert first.ticket == second.ticket != other.ticket
        assert first.manifest.cloud_fingerprint == other.manifest.cloud_fingerprint
        assert first.manifest.cloud_fingerprint != first.manifest.desk_fingerprint
        assert [(p.slot, p.owner) for p in first.manifest.positions] == [
            ("R1", "cloud"),
            ("W1", "desk"),
        ]
        requests = {first.request_id(i) for i in range(32)}
        assert len(requests) == 32
        assert requests == {second.request_id(i) for i in range(32)}
        assert first.actor(0) == second.actor(0) != other.actor(0)
        with pytest.raises(ValueError):
            first.actor(-1)
        with closing(sqlite3.connect(first.cloud)) as db, db:
            db.execute("DELETE FROM fixture_shift")
        for path in (first.desk, second.cloud, second.desk):
            with closing(sqlite3.connect(path)) as db:
                assert db.execute(
                    "SELECT shift, digest FROM fixture_shift"
                ).fetchall() == [(first.manifest.shift, first.manifest.digest)]
    assert not list(tmp_path.iterdir())


def test_injected_clock_and_exception_cleanup(tmp_path: Path) -> None:
    start = datetime(2026, 12, 20, tzinfo=UTC)
    clock = Clock(start)
    with (
        pytest.raises(ValueError, match="backwards"),
        trial("clock", root=tmp_path, mode="test", clock=clock) as case,
    ):
        clock.advance(timedelta(minutes=5))
        assert case.clock.now() == start + timedelta(seconds=300)
        case.clock.advance(timedelta(seconds=-1))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("mode", "environment"),
    [
        ("deployed", {}),
        ("unknown", {}),
        ("test", {"EMBER_MODE": "production"}),
        ("test", {"AWS_LAMBDA_FUNCTION_NAME": "synthetic"}),
    ],
)
def test_reject_deployed_configuration(
    mode: str,
    environment: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with (
        pytest.raises(RuntimeError, match="test mode"),
        trial("trial", root=tmp_path, mode=mode),
    ):
        pytest.fail("Unexpected fixture access")
    assert not list(tmp_path.iterdir())


def test_reference_messages_match_seed(tmp_path: Path) -> None:
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    with trial(vectors["seed"], root=tmp_path, mode="test") as case:
        for kind in ("P1", "A1"):
            message = vectors["messages"][kind]
            assert set(message) == {"spki", "token"}
            body, signature = message["token"].split(".")
            assert signature and len(message["token"]) <= 512
            fields = [kind, case.manifest.site, case.manifest.shift, "R1", case.ticket]
            expected = json.dumps(fields, separators=(",", ":")).encode()
            assert body == base64.urlsafe_b64encode(expected).decode().rstrip("=")
