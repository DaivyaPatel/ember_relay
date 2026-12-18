"""Role-bound public verification and canonical bytes for signing."""

import hashlib
import json
import re
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .manifest import ApprovedShift
from .messages import Kind, Verifier


class Signer(Protocol):
    def sign(self, ticket: str) -> str:
        """Return the complete QR envelope for a ticket in the bound shift."""
        ...


def signing_body(active: ApprovedShift, kind: Kind, ticket: str) -> bytes:
    if kind not in ("P1", "A1") or not re.fullmatch("[0-9a-f]{24}", ticket):
        raise ValueError("Invalid signing fields")
    manifest = active.manifest
    fields = [kind, manifest.site, manifest.shift, "R1", ticket]
    return json.dumps(fields, separators=(",", ":")).encode("utf-8")


def verifier(active: ApprovedShift, kind: Kind, spki: bytes) -> Verifier:
    """Pin the canonical DER key to the expected role before accepting signatures."""
    if kind not in ("P1", "A1"):
        raise ValueError("Unknown signing authority")
    manifest = active.manifest
    fingerprint = (
        manifest.cloud_fingerprint if kind == "P1" else manifest.desk_fingerprint
    )
    if hashlib.sha256(spki).hexdigest() != fingerprint:
        raise ValueError("Public key does not match shift authority")
    key = serialization.load_der_public_key(spki)
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(
        key.curve, ec.SECP256R1
    ):
        raise ValueError("Expected a P-256 public key")
    if (
        key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        != spki
    ):
        raise ValueError("Expected canonical DER public key")
    prefix = f'["{kind}",'.encode()

    def check(body: bytes, signature: bytes) -> bool:
        try:
            key.verify(signature, body, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        return body.startswith(prefix)

    return check
