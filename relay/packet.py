"""E1: authenticated batches of thermal and CPU utilization samples."""

import hashlib
import struct
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from ember_protocol import encode_envelope, verify_envelope

HEADER = struct.Struct(">2s8sQQB")
SAMPLE = struct.Struct(">HhB")
LIMIT = 32


def public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def identity(public: bytes) -> bytes:
    return hashlib.sha256(public).digest()[:8]


@dataclass(frozen=True)
class Reading:
    offset_ms: int
    temperature: int
    cpu: int

    def pack(self) -> bytes:
        if not (
            0 <= self.offset_ms <= 65535
            and -5000 <= self.temperature <= 15000
            and 0 <= self.cpu <= 100
        ):
            raise ValueError("Sample outside instrument range")
        return SAMPLE.pack(self.offset_ms, self.temperature, self.cpu)


@dataclass(frozen=True)
class Frame:
    node: bytes
    seq: int
    timestamp: int
    readings: tuple[Reading, ...]

    def body(self) -> bytes:
        if (
            len(self.node) != 8
            or not 0 < self.seq < 2**63
            or not 0 < self.timestamp < 2**63
            or not 1 <= len(self.readings) <= LIMIT
        ):
            raise ValueError("Invalid frame")
        if any(
            a.offset_ms >= b.offset_ms
            for a, b in zip(self.readings, self.readings[1:], strict=False)
        ):
            raise ValueError("Non-increasing sample times")
        return HEADER.pack(
            b"E1", self.node, self.seq, self.timestamp, len(self.readings)
        ) + b"".join(r.pack() for r in self.readings)

    @property
    def reference(self) -> str:
        return hashlib.sha256(self.body()).hexdigest()[:12]

    def sign(self, key: ec.EllipticCurvePrivateKey) -> str:
        if (
            not isinstance(key.curve, ec.SECP256R1)
            or identity(public_bytes(key.public_key())) != self.node
        ):
            raise ValueError("Instrument mismatch")
        body = self.body()
        return encode_envelope(body, key.sign(body, ec.ECDSA(hashes.SHA256())))

    def report(self) -> dict[str, object]:
        return dict(
            node=self.node.hex(),
            seq=self.seq,
            ref=self.reference,
            timestamp=self.timestamp,
            bytes=len(self.body()),
            samples=[[r.offset_ms, r.temperature, r.cpu] for r in self.readings],
        )


def decode(token: str, public: bytes) -> Frame:
    key = serialization.load_der_public_key(public)
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(
        key.curve, ec.SECP256R1
    ):
        raise ValueError("Expected a pinned P-256 public key")

    def valid(body: bytes, sig: bytes) -> bool:
        try:
            key.verify(sig, body, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        return True

    body = verify_envelope(token, valid)
    if len(body) < HEADER.size:
        raise ValueError("Truncated frame")
    version, node, seq, stamp, n = HEADER.unpack_from(body)
    if (
        version != b"E1"
        or node != identity(public)
        or len(body) != HEADER.size + n * SAMPLE.size
    ):
        raise ValueError("Invalid telemetry header")
    frame = Frame(
        node,
        seq,
        stamp,
        tuple(Reading(*r) for r in SAMPLE.iter_unpack(body[HEADER.size :])),
    )
    if frame.body() != body:
        raise ValueError("Invalid encoding")
    return frame
