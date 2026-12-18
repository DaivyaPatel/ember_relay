"""Explicit first-time provisioning and fail-closed desk startup."""

import argparse
import getpass
import hashlib
import os
import stat
import sys
from pathlib import Path

from basera_protocol.trust import TrustedKeys, fingerprint
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .signing import ReceiptSigner

KEY_FILE = "desk.pem"


class KeyReview(RuntimeError):
    """Signing requires operator review of the original key and its storage."""


def _public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def provision(directory: Path, passphrase: bytes) -> bytes:
    """Create a new store exactly once and return only the desk public key."""
    if not passphrase.strip():
        raise ValueError("A nonempty key passphrase is required")
    directory.mkdir(mode=0o700)
    key = ec.generate_private_key(ec.SECP256R1())
    encrypted = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(passphrase),
    )
    fd = os.open(directory / KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(encrypted)
        output.flush()
        os.fsync(output.fileno())
    return _public(key)


def _check_access(info: os.stat_result) -> None:
    if sys.platform != "win32" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise KeyReview("Desk key storage must be owner-only")


def _read(directory: Path) -> bytes:
    try:
        parent = directory.lstat()
        if not stat.S_ISDIR(parent.st_mode) or directory.is_junction():
            raise KeyReview("Invalid desk key directory")
        _check_access(parent)
        path = directory / KEY_FILE
        if not stat.S_ISREG(path.lstat().st_mode):
            raise KeyReview("Invalid desk key file")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            info = os.fstat(source.fileno())
            _check_access(info)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_size > 4096
            ):
                raise KeyReview("Invalid desk key file")
            return source.read(4097)
    except OSError:
        raise KeyReview("Desk key storage unavailable") from None


def _unlock(data: bytes, passphrase: bytes) -> ec.EllipticCurvePrivateKey:
    try:
        key = serialization.load_pem_private_key(data, password=passphrase)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise KeyReview("Cannot unlock desk key") from None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
        key.curve, ec.SECP256R1
    ):
        raise KeyReview("Unexpected desk key type")
    return key


class DeskSession:
    """Check the enrolled key at startup and before every receipt."""

    def __init__(self, directory: Path, passphrase: bytes, trust: TrustedKeys):
        self._directory = directory.absolute()
        data = _read(self._directory)
        key = _unlock(data, passphrase)
        if _public(key) != trust.desk_spki:
            raise KeyReview("Desk key differs from the approved shift")
        self._digest = hashlib.sha256(data).digest()
        self._signer: ReceiptSigner | None = ReceiptSigner(trust.active, key)

    @property
    def needs_review(self) -> bool:
        return self._signer is None

    def sign(self, ticket: str) -> str:
        if self._signer is None:
            raise KeyReview("Desk key review required")
        try:
            if hashlib.sha256(_read(self._directory)).digest() != self._digest:
                raise KeyReview("Desk key file changed")
        except KeyReview:
            self._signer = None
            raise
        return self._signer.sign(ticket)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "export"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("public_file", type=Path)
    args = parser.parse_args()
    if args.public_file.exists():
        parser.error("Choose a new public file path")
    if not sys.stdin.isatty():
        parser.error("Use an interactive terminal for the passphrase")
    password = getpass.getpass("Desk key passphrase: ").encode()
    try:
        if args.action == "init":
            if password != getpass.getpass("Confirm passphrase: ").encode():
                parser.error("Passphrases differ")
            public = provision(args.directory, password)
        else:
            public = _public(_unlock(_read(args.directory), password))
        with args.public_file.open("xb") as output:
            output.write(public)
    except (OSError, ValueError, KeyReview):
        parser.error(
            "Check paths, permissions and passphrase. Use export for an existing store."
        )
    print(f"Desk public key SHA-256 {fingerprint(public)}")


if __name__ == "__main__":
    main()
