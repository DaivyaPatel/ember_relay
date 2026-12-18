"""Validate authenticated QR bodies against the receiving endpoint's context."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, NamedTuple

from .envelope import EnvelopeError, verify_envelope
from .manifest import ApprovedShift

type Verifier = Callable[[bytes, bytes], bool]
type Kind = Literal["P1", "A1"]


class ReviewReason(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIER_ERROR = "verifier_error"
    INVALID_BODY = "invalid_body"
    WRONG_KIND = "wrong_kind"
    WRONG_SITE = "wrong_site"
    WRONG_SHIFT = "wrong_shift"
    WRONG_SLOT = "wrong_slot"
    INVALID_TICKET = "invalid_ticket"
    TICKET_MISMATCH = "ticket_mismatch"


class MessageError(ValueError):
    def __init__(self, reason: ReviewReason) -> None:
        self.reason = reason
        super().__init__(reason.value)


class HandoffId(NamedTuple):
    """Shared reservation identity, independent of QR encoding and signer randomness."""

    site: str
    shift: str
    slot: Literal["R1"]
    ticket: str


@dataclass(frozen=True, slots=True)
class Message[K: Kind]:
    kind: K
    site: str
    shift: str
    slot: Literal["R1"]
    ticket: str

    @property
    def handoff_id(self) -> HandoffId:
        return HandoffId(self.site, self.shift, self.slot, self.ticket)


def _validate[K: Kind](
    token: str, verify: Verifier, active: ApprovedShift, kind: K
) -> Message[K]:
    try:
        body = verify_envelope(token, verify)
    except EnvelopeError:
        raise MessageError(ReviewReason.UNVERIFIED) from None
    except Exception:
        # External verifiers can include sensitive inputs in their exceptions.
        raise MessageError(ReviewReason.VERIFIER_ERROR) from None

    try:
        fields = json.loads(body.decode("utf-8"))
    except ValueError:
        raise MessageError(ReviewReason.INVALID_BODY) from None
    if (
        not isinstance(fields, list)
        or len(fields) != 5
        or not all(isinstance(value, str) for value in fields)
        or json.dumps(fields, separators=(",", ":")).encode() != body
    ):
        raise MessageError(ReviewReason.INVALID_BODY)

    received, site, shift, slot, ticket = fields
    if received != kind:
        raise MessageError(ReviewReason.WRONG_KIND)
    if site != active.manifest.site:
        raise MessageError(ReviewReason.WRONG_SITE)
    if shift != active.manifest.shift:
        raise MessageError(ReviewReason.WRONG_SHIFT)
    if slot != "R1":
        raise MessageError(ReviewReason.WRONG_SLOT)
    if not re.fullmatch("[0-9a-f]{24}", ticket):
        raise MessageError(ReviewReason.INVALID_TICKET)
    return Message(kind, site, shift, "R1", ticket)


def verify_pass(
    token: str, *, active: ApprovedShift, verify_cloud: Verifier
) -> Message[Literal["P1"]]:
    return _validate(token, verify_cloud, active, "P1")


def verify_receipt(
    token: str, *, active: ApprovedShift, verify_desk: Verifier, expected_ticket: str
) -> Message[Literal["A1"]]:
    message = _validate(token, verify_desk, active, "A1")
    if message.ticket != expected_ticket:
        raise MessageError(ReviewReason.TICKET_MISMATCH)
    return message
