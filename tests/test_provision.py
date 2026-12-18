import multiprocessing
import os
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from basera_desk.provision import KEY_FILE, DeskSession, KeyReview, main, provision
from basera_protocol import ApprovedShift, Manifest, verify_receipt
from basera_protocol.signatures import verifier
from basera_protocol.trust import TrustedKeys, fingerprint
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

PASSWORD = b"synthetic test only"
TICKET = "0123456789abcdef01234567"


@pytest.fixture
def trust(tmp_path: Path) -> TrustedKeys:
    desk = provision(tmp_path / "keys", PASSWORD)
    cloud = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    manifest = Manifest.new(
        cloud_fingerprint=fingerprint(cloud),
        desk_fingerprint=fingerprint(desk),
        rescue_id="R",
        walk_in_id="W",
    )
    return TrustedKeys(
        active=ApprovedShift(
            manifest=manifest, cloud_digest=manifest.digest, desk_digest=manifest.digest
        ),
        cloud_spki=cloud,
        desk_spki=desk,
        confirmed_cloud=fingerprint(cloud),
        confirmed_desk=fingerprint(desk),
    )


def _restart(directory: Path, trust: TrustedKeys, old: str) -> None:
    session = DeskSession(directory, PASSWORD, trust)
    check = verifier(trust.active, "A1", trust.desk_spki)
    for token in (old, session.sign(TICKET)):
        receipt = verify_receipt(
            token, active=trust.active, verify_desk=check, expected_ticket=TICKET
        )
        assert receipt.ticket == TICKET


def test_restart_in_fresh_process(tmp_path: Path, trust: TrustedKeys) -> None:
    directory = tmp_path / "keys"
    original = (directory / KEY_FILE).read_bytes()
    assert original.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----")
    assert PASSWORD not in original
    old = DeskSession(directory, PASSWORD, trust).sign(TICKET)
    process = multiprocessing.get_context("spawn").Process(
        target=_restart, args=(directory, trust, old)
    )
    process.start()
    try:
        process.join(15)
        assert process.exitcode == 0
    finally:
        if process.is_alive():
            process.kill()
            process.join(5)
        process.close()
    assert (directory / KEY_FILE).read_bytes() == original


@pytest.mark.parametrize("change", ["missing", "replaced", "corrupt"])
def test_key_loss_stops_active_and_restarted_desk(
    tmp_path: Path, trust: TrustedKeys, change: str
) -> None:
    directory = tmp_path / "keys"
    session = DeskSession(directory, PASSWORD, trust)
    path = directory / KEY_FILE
    original = path.read_bytes()
    if change == "missing":
        path.unlink()
    elif change == "replaced":
        provision(tmp_path / "other", PASSWORD)
        path.write_bytes((tmp_path / "other" / KEY_FILE).read_bytes())
    else:
        path.write_bytes(b"broken")
    before = path.read_bytes() if path.exists() else None
    with pytest.raises(KeyReview):
        session.sign(TICKET)
    assert session.needs_review
    with pytest.raises(KeyReview):
        DeskSession(directory, PASSWORD, trust)
    with pytest.raises(FileExistsError):
        provision(directory, PASSWORD)
    assert (path.read_bytes() if path.exists() else None) == before
    path.write_bytes(original)
    with pytest.raises(KeyReview):
        session.sign(TICKET)


def test_passphrase_and_overwrite_protection(
    tmp_path: Path, trust: TrustedKeys
) -> None:
    directory = tmp_path / "keys"
    with pytest.raises(ValueError):
        provision(tmp_path / "empty", b" ")
    with pytest.raises(FileExistsError):
        provision(directory, PASSWORD)
    with pytest.raises(KeyReview):
        DeskSession(directory, b"wrong", trust)
    assert not DeskSession(directory, PASSWORD, trust).needs_review


def test_operator_and_manifest_must_agree(trust: TrustedKeys) -> None:
    with pytest.raises(ValueError, match="Operator"):
        replace(trust, confirmed_cloud=trust.confirmed_desk)
    with pytest.raises(ValueError, match="Operator"):
        replace(trust, confirmed_desk="")
    with pytest.raises(ValueError, match="authority"):
        replace(trust, desk_spki=trust.cloud_spki, confirmed_desk=trust.confirmed_cloud)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_reject_public_permissions_and_symlink(
    tmp_path: Path, trust: TrustedKeys
) -> None:
    directory = tmp_path / "keys"
    path = directory / KEY_FILE
    assert directory.stat().st_mode & 0o077 == 0
    assert path.stat().st_mode & 0o077 == 0
    path.chmod(0o644)
    with pytest.raises(KeyReview):
        DeskSession(directory, PASSWORD, trust)
    path.chmod(0o600)
    path.rename(directory / "saved")
    path.symlink_to(directory / "saved")
    with pytest.raises(KeyReview):
        DeskSession(directory, PASSWORD, trust)


def test_operator_exports_only_public_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = tmp_path / "store"
    for action in ("init", "export"):
        output = tmp_path / f"{action}.der"
        with (
            patch.object(
                sys, "argv", ["provision", action, str(directory), str(output)]
            ),
            patch.object(sys.stdin, "isatty", return_value=True),
            patch("getpass.getpass", return_value=PASSWORD.decode()),
        ):
            main()
        public = output.read_bytes()
        assert isinstance(
            serialization.load_der_public_key(public), ec.EllipticCurvePublicKey
        )
        assert (
            capsys.readouterr().out.strip()
            == "Desk public key SHA-256 " + fingerprint(public)
        )
    assert (tmp_path / "init.der").read_bytes() == (
        tmp_path / "export.der"
    ).read_bytes()
