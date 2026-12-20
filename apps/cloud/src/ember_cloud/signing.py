"""Issue acquisition permits using an injected KMS client."""

from collections.abc import Mapping
from typing import Literal, Protocol

from ember_protocol import ApprovedShift, encode_envelope
from ember_protocol.signatures import signing_body, verifier


class KmsClient(Protocol):
    def sign(
        self,
        *,
        KeyId: str,
        Message: bytes,
        MessageType: Literal["RAW"],
        SigningAlgorithm: Literal["ECDSA_SHA_256"],
    ) -> Mapping[str, object]: ...


class PassSigner:
    def __init__(
        self, active: ApprovedShift, client: KmsClient, key_id: str, spki: bytes
    ):
        if not key_id.strip():
            raise ValueError("Missing KMS key identifier")
        self._active = active
        self._client = client
        self._key_id = key_id
        self._verify = verifier(active, "P1", spki)

    def sign(self, ticket: str) -> str:
        body = signing_body(self._active, "P1", ticket)
        response = self._client.sign(
            KeyId=self._key_id,
            Message=body,
            MessageType="RAW",
            SigningAlgorithm="ECDSA_SHA_256",
        )
        signature = response.get("Signature")
        if (
            response.get("SigningAlgorithm") != "ECDSA_SHA_256"
            or not isinstance(signature, bytes)
            or not self._verify(body, signature)
        ):
            raise ValueError("Invalid KMS signing response")
        return encode_envelope(body, signature)
