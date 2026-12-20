"""Instrument signing keys. Keep the enrolled Pi file layout compatible."""

import os
import stat
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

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
        raise KeyReview("Instrument key storage must be owner-only")


def read_key(directory: Path) -> bytes:
    try:
        parent = directory.lstat()
        if not stat.S_ISDIR(parent.st_mode) or directory.is_junction():
            raise KeyReview("Invalid instrument key directory")
        _check_access(parent)
        path = directory / KEY_FILE
        if not stat.S_ISREG(path.lstat().st_mode):
            raise KeyReview("Invalid instrument key file")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            info = os.fstat(source.fileno())
            _check_access(info)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_size > 4096
            ):
                raise KeyReview("Invalid instrument key file")
            return source.read(4097)
    except OSError:
        raise KeyReview("Instrument key storage unavailable") from None


def passphrase_file(path: Path) -> bytes:
    """Read a single owner-only POSIX credential, outside the project."""
    if os.name != "posix":
        raise ValueError("Passphrase files require POSIX permissions")
    flags = os.O_RDONLY | vars(os)["O_NOFOLLOW"] | vars(os)["O_NONBLOCK"]
    with os.fdopen(os.open(path, flags), "rb") as source:
        info = os.fstat(source.fileno())
        _check_access(info)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise KeyReview("Expected a private regular file")
        data = source.read(1026)
    password = data.removesuffix(b"\n").removesuffix(b"\r")
    if (
        not password.strip()
        or len(password) > 1024
        or b"\n" in password
        or b"\r" in password
    ):
        raise ValueError("Expected a single passphrase line")
    return password
