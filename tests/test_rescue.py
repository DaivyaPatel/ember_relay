import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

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


def test_preview_and_dispute(tmp_path: Path) -> None:
    e = Exercise(tmp_path / "s.db")
    a = replace(e.action, confirmed=False)
    code = e.code()
    body = signing_body(e.active, "P1", "a" * 24)
    for bad in ("", "unreadable", e.encode(body.replace(b"DEMO7", b"OTHER"))):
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
