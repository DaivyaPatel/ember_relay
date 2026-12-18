"""Bind public keys to independent operator confirmations and an approved shift."""

import hashlib
from dataclasses import dataclass

from .manifest import ApprovedShift
from .signatures import verifier


def fingerprint(spki: bytes) -> str:
    return hashlib.sha256(spki).hexdigest()


@dataclass(frozen=True, slots=True, kw_only=True)
class TrustedKeys:
    active: ApprovedShift
    cloud_spki: bytes
    desk_spki: bytes
    confirmed_cloud: str
    confirmed_desk: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.cloud_spki, bytes)
            or not isinstance(self.desk_spki, bytes)
            or self.confirmed_cloud != fingerprint(self.cloud_spki)
            or self.confirmed_desk != fingerprint(self.desk_spki)
        ):
            raise ValueError("Operator fingerprint mismatch")
        verifier(self.active, "P1", self.cloud_spki)
        verifier(self.active, "A1", self.desk_spki)
