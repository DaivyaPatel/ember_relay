import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from relay.__main__ import main
from relay.keys import KeyReview, passphrase_file, provision, read_key
from relay.packet import Reading
from relay.storage import replay


def test_capture_with_enrolled_key(tmp_path: Path) -> None:
    secret = b"test-only"
    pub = provision(tmp_path / "keys", secret)
    (tmp_path / "desk.der").write_bytes(pub)
    assert b"ENCRYPTED PRIVATE KEY" in read_key(tmp_path / "keys")
    with (
        patch.object(
            sys,
            "argv",
            [
                "ember",
                "--home",
                str(tmp_path),
                "capture",
                "http://localhost:8787",
                "--passphrase-file",
                "unused",
            ],
        ),
        patch("relay.keys.passphrase_file", return_value=secret),
        patch("getpass.getpass", side_effect=AssertionError),
        patch("relay.__main__.sample", return_value=(Reading(500, 4500, 12),)),
        patch("relay.__main__.qr") as display,
    ):
        main()
    frame, token = replay(tmp_path / "telemetry.sqlite", pub, 1)
    assert frame.readings[0].cpu == 12
    display.assert_called_once_with("http://localhost:8787/#" + token)


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
def test_credential_permissions(tmp_path: Path) -> None:
    p = tmp_path / "credential"
    p.write_bytes(b"test-only\n")
    p.chmod(0o600)
    assert passphrase_file(p) == b"test-only"
    p.chmod(0o644)
    with pytest.raises(KeyReview):
        passphrase_file(p)
    link = tmp_path / "link"
    link.symlink_to(p)
    with pytest.raises(OSError):
        passphrase_file(link)


def test_unsupported_permissions(tmp_path: Path) -> None:
    path = tmp_path / "missing"
    with patch("relay.keys.os.name", "nt"), pytest.raises(ValueError, match="POSIX"):
        passphrase_file(path)
