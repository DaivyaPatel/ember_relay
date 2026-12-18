"""Bounded QR transport for signed pass and receipt bytes."""

import base64
import re
from collections.abc import Callable
from typing import Final

MAX_TOKEN_LENGTH: Final = 512


class EnvelopeError(ValueError):
    """The scanned message must not advance to payload processing."""


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _decode(segment: str) -> bytes:
    if len(segment) % 4 == 1 or not re.fullmatch(r"[A-Za-z0-9_-]+", segment):
        raise EnvelopeError("Invalid envelope segment")
    decoded = base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))
    # Reject aliases with nonzero unused bits in the last character.
    if _encode(decoded) != segment:
        raise EnvelopeError("Noncanonical envelope segment")
    return decoded


def encode_envelope(body: bytes, signature: bytes) -> str:
    """Transport the original signed bytes without interpreting their contents."""
    if not body or not signature:
        raise EnvelopeError("Empty envelope field")
    if len(body) + len(signature) > (MAX_TOKEN_LENGTH - 1) * 3 // 4:
        raise EnvelopeError("Envelope too large")
    token = f"{_encode(body)}.{_encode(signature)}"
    if len(token) > MAX_TOKEN_LENGTH:
        raise EnvelopeError("Envelope too large")
    return token


def verify_envelope(token: str, verify: Callable[[bytes, bytes], bool]) -> bytes:
    """Release body bytes only after the caller's trusted verifier accepts them."""
    if (
        not isinstance(token, str)
        or len(token) > MAX_TOKEN_LENGTH
        or not token.isascii()
        or token.count(".") != 1
    ):
        raise EnvelopeError("Invalid envelope")
    encoded_body, encoded_signature = token.split(".")
    body = _decode(encoded_body)
    signature = _decode(encoded_signature)
    if verify(body, signature) is not True:
        raise EnvelopeError("Signature rejected")
    return body
