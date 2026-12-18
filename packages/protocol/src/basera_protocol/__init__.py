"""Public wire contract shared by the desk and dispatch."""

from typing import Final

from .envelope import MAX_TOKEN_LENGTH, EnvelopeError, encode_envelope, verify_envelope
from .manifest import ApprovedShift, Manifest, Position
from .messages import (
    HandoffId,
    Message,
    MessageError,
    ReviewReason,
    verify_pass,
    verify_receipt,
)

__all__ = [
    "MAX_TOKEN_LENGTH",
    "PROTOCOL_VERSION",
    "ApprovedShift",
    "EnvelopeError",
    "HandoffId",
    "Manifest",
    "Message",
    "MessageError",
    "Position",
    "ReviewReason",
    "encode_envelope",
    "verify_envelope",
    "verify_pass",
    "verify_receipt",
]

PROTOCOL_VERSION: Final = "1"
