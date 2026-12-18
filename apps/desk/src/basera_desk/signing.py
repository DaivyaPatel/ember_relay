"""Sign caretaker receipts locally with a provisioned P-256 key."""

from basera_protocol import ApprovedShift, encode_envelope
from basera_protocol.signatures import signing_body, verifier
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class ReceiptSigner:
    def __init__(self, active: ApprovedShift, key: ec.EllipticCurvePrivateKey):
        spki = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        verifier(active, "A1", spki)
        self._active = active
        self._key = key

    def sign(self, ticket: str) -> str:
        body = signing_body(self._active, "A1", ticket)
        signature = self._key.sign(body, ec.ECDSA(hashes.SHA256()))
        return encode_envelope(body, signature)
