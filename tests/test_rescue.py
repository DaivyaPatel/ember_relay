import asyncio
import hashlib
import multiprocessing
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from ember_desk.admission import Action, Desk
from ember_desk.ledger import ledger, provision
from ember_desk.rescue import Rescue, Result
from ember_desk.signing import ReceiptSigner
from ember_protocol import ApprovedShift, Manifest, encode_envelope
from ember_protocol.signatures import signing_body


def public(k: ec.EllipticCurvePrivateKey) -> bytes:
    return k.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


class Exercise:
    def __init__(self, path: Path):
        self.path = path
        self.cloud = ec.generate_private_key(ec.SECP256R1())
        self.local = ec.generate_private_key(ec.SECP256R1())
        m = Manifest.new(
            cloud_fingerprint=hashlib.sha256(public(self.cloud)).hexdigest(),
            desk_fingerprint=hashlib.sha256(public(self.local)).hexdigest(),
            rescue_id="R",
            walk_in_id="W",
        )
        self.active = ApprovedShift(
            manifest=m, cloud_digest=m.digest, desk_digest=m.digest
        )
        provision(path, self.active)
        self.open()

    def open(self) -> None:
        desk = Desk(self.path, self.active)
        self.action = Action("http://localhost:8765", desk.local_token, True)
        self.rescue = Rescue(
            desk,
            public(self.cloud),
            public(self.local),
            ReceiptSigner(self.active, self.local),
        )

    def code(self, ticket: str = "a" * 24) -> str:
        body = signing_body(self.active, "P1", ticket)
        return self.encode(body)

    def encode(self, body: bytes) -> str:
        return encode_envelope(body, self.cloud.sign(body, ec.ECDSA(hashes.SHA256())))

    def counts(self) -> tuple[int, int]:
        with ledger(self.path, self.active) as db:
            return (
                db.execute("SELECT count(*) FROM visits").fetchone()[0],
                db.execute("SELECT count(*) FROM receipts WHERE pending=1").fetchone()[
                    0
                ],
            )


def test_lost_desk(tmp_path: Path) -> None:
    old = Exercise(tmp_path / "original.db")
    code = old.code()
    assert old.rescue.confirm(old.action, code).state == "recorded"
    blank = tmp_path / "blank.db"
    blank.touch()
    with pytest.raises(ValueError, match="schema"):
        Desk(blank, old.active)
    # Keep the same keys to isolate the shift boundary.
    m = replace(
        old.active.manifest, shift=Exercise(tmp_path / "seed.db").active.manifest.shift
    )
    old.active = ApprovedShift(manifest=m, cloud_digest=m.digest, desk_digest=m.digest)
    old.path = tmp_path / "replacement.db"
    provision(old.path, old.active)
    old.open()
    assert old.rescue.confirm(old.action, code) == Result("review")
    assert old.counts() == (0, 0)


def test_preview_and_dispute(tmp_path: Path) -> None:
    e = Exercise(tmp_path / "s.db")
    a = replace(e.action, confirmed=False)
    code = e.code()
    body = signing_body(e.active, "P1", "a" * 24)
    stale = body.replace(e.active.manifest.shift.encode(), b"old-shift-id")
    tampered = code[:-10] + ("a" if code[-10] != "a" else "b") + code[-9:]
    for bad in (
        "",
        "unreadable",
        tampered,
        e.encode(stale),
        e.encode(body.replace(b"DEMO7", b"OTHER")),
    ):
        assert e.rescue.preview(a, bad) == Result("review")
        assert e.rescue.confirm(e.action, bad) == Result("review")
    for _ in range(3):
        assert e.rescue.preview(a, code) == Result(
            "ready", ("DEMO7", e.active.manifest.shift, "R1")
        )
    with pytest.raises(PermissionError):
        e.rescue.confirm(a, code)
    assert e.counts() == (0, 0)
    assert e.rescue.desk.walk_in(e.action) == "recorded"
    e.rescue.confirm(e.action, code)
    assert e.rescue.preview(a, code).state == "already_recorded"
    for method in (e.rescue.preview, e.rescue.confirm):
        assert method(e.action, e.code("b" * 24)) == Result("contact_control")
    assert e.counts() == (2, 1)


def test_concurrent_rescans(tmp_path: Path) -> None:
    e = Exercise(tmp_path / "s.db")
    with ThreadPoolExecutor(16) as pool:
        rows = list(pool.map(lambda _: e.rescue.confirm(e.action, e.code()), range(16)))
    assert sum(r.state == "recorded" for r in rows) == 1
    assert sum(r.state == "existing" for r in rows) == 15
    assert rows[0].receipt and len({r.receipt for r in rows}) == 1
    assert e.counts() == (1, 1)
    e.open()
    assert e.rescue.confirm(e.action, e.code()).receipt == rows[0].receipt


def test_rollback_and_retry(tmp_path: Path) -> None:
    e = Exercise(tmp_path / "s.db")
    code = e.code()
    e.rescue.signer = Mock()
    e.rescue.signer.sign.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        e.rescue.confirm(e.action, code)
    assert e.counts() == (0, 0)
    e.open()
    with ledger(e.path, e.active, write=True) as db:
        db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT,'full'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        e.rescue.confirm(e.action, code)
    assert e.counts() == (0, 0)
    with ledger(e.path, e.active, write=True) as db:
        db.execute("DROP TRIGGER fail")
    assert e.rescue.confirm(e.action, code).state == "recorded"


def test_locked_file(tmp_path: Path) -> None:
    e = Exercise(tmp_path / "s.db")
    with (
        ledger(e.path, e.active, write=True),
        pytest.raises(sqlite3.OperationalError, match="locked"),
    ):
        e.rescue.confirm(e.action, e.code())
    assert e.counts() == (0, 0)
    assert e.rescue.confirm(e.action, e.code()).state == "recorded"


def crash(
    path: Path,
    active: ApprovedShift,
    cloud: bytes,
    local: bytes,
    code: str,
    receipt: str,
    after: bool,
) -> None:
    desk = Desk(path, active)
    signer = Mock()
    signer.sign.return_value = receipt
    rescue = Rescue(desk, cloud, local, signer)
    connect = sqlite3.connect

    def db_with_hook(database: str, *, uri: bool, timeout: float) -> sqlite3.Connection:
        db = connect(database, uri=uri, timeout=timeout)

        def before_commit(statement: str) -> None:
            if statement == "COMMIT" and not after:
                os._exit(71)

        db.set_trace_callback(before_commit)
        return db

    with patch.object(sqlite3, "connect", db_with_hook):
        rescue.confirm(Action("http://localhost:8765", desk.local_token, True), code)
        os._exit(72)


@pytest.mark.parametrize("after", [False, True])
def test_process_exit(tmp_path: Path, after: bool) -> None:
    e = Exercise(tmp_path / "s.db")
    expected = e.rescue.signer.sign("a" * 24)
    child = multiprocessing.get_context("spawn").Process(
        target=crash,
        args=(
            e.path,
            e.active,
            public(e.cloud),
            public(e.local),
            e.code(),
            expected,
            after,
        ),
    )
    child.start()
    try:
        child.join(20)
        assert child.exitcode == (72 if after else 71)
    finally:
        if child.is_alive():
            child.kill()
            child.join(5)
        child.close()
    e.open()
    assert e.counts() == ((1, 1) if after else (0, 0))
    recovered = e.rescue.confirm(e.action, e.code())
    assert recovered.state == ("existing" if after else "recorded")
    if after:
        assert recovered.receipt == expected
    assert e.counts() == (1, 1)


def test_local_http(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    httpx = pytest.importorskip("httpx")
    from ember_desk.outbox import Outbox
    from ember_desk.server import create_app, transport

    e = Exercise(tmp_path / "shift.db")

    with pytest.raises(ValueError):
        transport("http://example.com", "https://staff.example", "x" * 43)
    box = Outbox(e.rescue.desk, lambda path, payload: (429, None))

    async def exercise() -> None:
        origin = "http://localhost:8765"
        transport = httpx.ASGITransport(app=create_app(e.rescue, box))
        async with httpx.AsyncClient(transport=transport, base_url=origin) as client:
            for path in ("/", "/desk.js"):
                page = await client.get(path)
                assert page.status_code == 200 and "https://" not in page.text
                assert e.action.token not in page.text
            assert (await client.get("/docs")).status_code == 404
            headers = {"Origin": origin, "Authorization": "Bearer " + e.action.token}
            body = {"code": e.code(), "confirm": "confirm"}
            for invalid in (
                {},
                dict(headers, Origin="https://other.example"),
                dict(headers, Host="other.example"),
            ):
                assert (
                    await client.post("/desk/confirm", headers=invalid, json=body)
                ).status_code == 403
            assert (
                await client.post("/desk/confirm", headers=headers, json={})
            ).status_code == 403
            preview = await client.post("/desk/preview", headers=headers, json=body)
            assert preview.json()["state"] == "ready"
            assert e.counts() == (0, 0)
            assert (
                await client.post("/desk/confirm", headers=headers, json=body)
            ).json()["state"] == "recorded"
            assert e.counts() == (1, 1)
            assert (
                await client.post("/desk/retry", headers=headers, json={})
            ).status_code == 403
            retry = await client.post(
                "/desk/retry", headers=headers, json={"confirm": "retry"}
            )
            assert retry.json()["delivery"] == "throttled"
            availability = await client.post(
                "/desk/availability", headers=headers, json={}
            )
            assert (
                availability.json()["configured"]
                and availability.json()["delivery"] == "throttled"
            )
            assert "receipt" not in availability.text

    asyncio.run(exercise())
