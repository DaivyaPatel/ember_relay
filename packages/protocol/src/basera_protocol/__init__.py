"""Public wire contract shared by the desk and dispatch."""

from typing import Final

from .envelope import MAX_TOKEN_LENGTH, EnvelopeError, encode_envelope, verify_envelope
from .manifest import ApprovedShift, Manifest, Position

__all__ = [
    "MAX_TOKEN_LENGTH",
    "PROTOCOL_VERSION",
    "ApprovedShift",
    "EnvelopeError",
    "Manifest",
    "Position",
    "encode_envelope",
    "verify_envelope",
]

PROTOCOL_VERSION: Final = "1"
