import base64
import hashlib
from unittest.mock import Mock

import pytest
from basera_cloud.signing import PassSigner
from basera_desk.signing import ReceiptSigner
from basera_protocol import ApprovedShift, Manifest, verify_pass, verify_receipt
from basera_protocol.signatures import Signer, signing_body, verifier
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

TICKET = "0123456789abcdef01234567"
type Key = ec.EllipticCurvePrivateKey


def public(key: Key) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def approve(cloud: Key, desk: Key) -> ApprovedShift:
    manifest = Manifest.new(
        cloud_fingerprint=hashlib.sha256(public(cloud)).hexdigest(),
        desk_fingerprint=hashlib.sha256(public(desk)).hexdigest(),
        rescue_id="R",
        walk_in_id="W",
    )
    return ApprovedShift(
        manifest=manifest, cloud_digest=manifest.digest, desk_digest=manifest.digest
    )


@pytest.fixture
def keys() -> tuple[Key, Key]:
    return ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(
        ec.SECP256R1()
    )


def check_single_hash(signer: Signer, key: Key, expected: bytes) -> str:
    token = signer.sign(TICKET)
    body, signature = (
        base64.urlsafe_b64decode(part + "==") for part in token.split(".")
    )
    assert body == expected
    assert (
        utils.encode_dss_signature(*utils.decode_dss_signature(signature)) == signature
    )
    digest = hashlib.sha256(body).digest()
    key.public_key().verify(
        signature, digest, ec.ECDSA(utils.Prehashed(hashes.SHA256()))
    )
    with pytest.raises(InvalidSignature):
        key.public_key().verify(signature, digest, ec.ECDSA(hashes.SHA256()))
    return token


def test_signed_handoff(keys: tuple[Key, Key]) -> None:
    cloud, desk = keys
    active = approve(cloud, desk)
    body = signing_body(active, "P1", TICKET)
    client = Mock()
    client.sign.return_value = {
        "SigningAlgorithm": "ECDSA_SHA_256",
        "Signature": cloud.sign(body, ec.ECDSA(hashes.SHA256())),
    }
    issuer = PassSigner(active, client, "test-key", public(cloud))
    token = check_single_hash(issuer, cloud, body)
    client.sign.assert_called_once_with(
        KeyId="test-key",
        Message=body,
        MessageType="RAW",
        SigningAlgorithm="ECDSA_SHA_256",
    )
    claim = verify_pass(
        token, active=active, verify_cloud=verifier(active, "P1", public(cloud))
    )
    receipt = check_single_hash(
        ReceiptSigner(active, desk), desk, signing_body(active, "A1", TICKET)
    )
    arrival = verify_receipt(
        receipt,
        active=active,
        verify_desk=verifier(active, "A1", public(desk)),
        expected_ticket=claim.ticket,
    )
    assert arrival.ticket == claim.ticket == TICKET


def test_tampering_and_wrong_roles(keys: tuple[Key, Key]) -> None:
    cloud, desk = keys
    active = approve(cloud, desk)
    check = verifier(active, "P1", public(cloud))
    body = signing_body(active, "P1", TICKET)
    signature = cloud.sign(body, ec.ECDSA(hashes.SHA256()))
    assert check(body, signature)
    assert not check(body.replace(TICKET.encode(), b"a" * 24), signature)
    assert not check(body, signature[:-1])
    assert not check(body, signature + b"\0")
    assert not check(body, desk.sign(body, ec.ECDSA(hashes.SHA256())))
    wrong = signing_body(active, "A1", TICKET)
    assert not check(wrong, cloud.sign(wrong, ec.ECDSA(hashes.SHA256())))
    with pytest.raises(ValueError, match="authority"):
        verifier(active, "A1", public(cloud))
    with pytest.raises(ValueError, match="authority"):
        ReceiptSigner(active, cloud)
    with pytest.raises(ValueError, match="authority"):
        PassSigner(active, Mock(), "test-key", public(desk))


@pytest.mark.parametrize("curve", [ec.SECP384R1(), ec.SECP256K1()])
def test_pinned_wrong_curve_still_rejected(
    curve: ec.EllipticCurve, keys: tuple[Key, Key]
) -> None:
    wrong = ec.generate_private_key(curve)
    with pytest.raises(ValueError, match="P-256"):
        ReceiptSigner(approve(keys[0], wrong), wrong)
    with pytest.raises(ValueError, match="P-256"):
        PassSigner(approve(wrong, keys[1]), Mock(), "test-key", public(wrong))


def test_kms_cannot_return_untrusted_signature(keys: tuple[Key, Key]) -> None:
    cloud, desk = keys
    active = approve(cloud, desk)
    client = Mock()
    signer = PassSigner(active, client, "test-key", public(cloud))
    body = signing_body(active, "P1", TICKET)
    with pytest.raises(ValueError):
        signer.sign("bad")
    client.sign.assert_not_called()
    for response in (
        {},
        {"SigningAlgorithm": "ECDSA_SHA_256", "Signature": "not bytes"},
        {
            "SigningAlgorithm": "ECDSA_SHA_256",
            "Signature": desk.sign(body, ec.ECDSA(hashes.SHA256())),
        },
        {
            "SigningAlgorithm": "ECDSA_SHA_384",
            "Signature": cloud.sign(body, ec.ECDSA(hashes.SHA256())),
        },
    ):
        client.sign.return_value = response
        with pytest.raises(ValueError, match="Invalid KMS"):
            signer.sign(TICKET)
    client.sign.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        signer.sign(TICKET)
