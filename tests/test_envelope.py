import base64
import json
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest
from basera_protocol import (
    MAX_TOKEN_LENGTH,
    EnvelopeError,
    encode_envelope,
    verify_envelope,
)

from tools.fixtures import VECTORS


@pytest.mark.parametrize("kind", ["P1", "A1"])
def test_public_vectors_preserve_exact_signed_bytes(kind: str) -> None:
    token = json.loads(VECTORS.read_text(encoding="utf-8"))["messages"][kind]["token"]
    body, signature = (
        base64.urlsafe_b64decode(field + "==") for field in token.split(".")
    )
    assert encode_envelope(body, signature) == token
    verify = Mock(return_value=True)
    assert verify_envelope(token, verify) == body
    verify.assert_called_once_with(body, signature)


def test_transport_does_not_parse_or_normalize_body() -> None:
    body = b" \xff\x00\r\n"
    signature = b"\xfb\xff"
    token = encode_envelope(body, signature)
    assert token.endswith(".-_8")
    verify = Mock(return_value=True)
    assert verify_envelope(token, verify) == body
    verify.assert_called_once_with(body, signature)


@pytest.mark.parametrize(
    "token",
    [
        "",
        ".",
        ".YQ",
        "YQ.",
        "YQ",
        "YQ..YQ",
        "YQ.YQ.YQ",
        "YQ==.YQ",
        "YQ.YQ=",
        "Y.YQ",
        "YQ.Y",
        "YQ.YQ\n",
        " YQ.YQ",
        "YQ.+/8",
        "YQ./w",
        "YQ.é",
        "YQ。YQ",
        "YR.YQ",
        "YQ.YR",
        "YQ.YWJ",
        "A" * 416 + "." + "A" * 96,
    ],
)
def test_bad_framing_never_calls_verifier(token: str) -> None:
    verify = Mock(return_value=True)
    with pytest.raises(EnvelopeError) as error:
        verify_envelope(token, verify)
    verify.assert_not_called()
    assert "YQ" not in str(error.value)


def test_size_limit_includes_separator_and_encoding_rounding() -> None:
    body, signature = bytes(311), bytes(72)
    token = encode_envelope(body, signature)
    assert len(token) == MAX_TOKEN_LENGTH == 512
    assert verify_envelope(token, Mock(return_value=True)) == body
    with pytest.raises(EnvelopeError):
        encode_envelope(bytes(312), signature)
    with pytest.raises(EnvelopeError):
        encode_envelope(bytes(310), bytes(73))


@pytest.mark.parametrize(("body", "signature"), [(b"", b"x"), (b"x", b"")])
def test_empty_fields(body: bytes, signature: bytes) -> None:
    with pytest.raises(EnvelopeError):
        encode_envelope(body, signature)


@pytest.mark.parametrize("result", [False, None, 1])
def test_requires_explicit_verification_success(result: object) -> None:
    with pytest.raises(EnvelopeError, match="Signature rejected"):
        verify_envelope("YQ.YQ", Mock(return_value=result))


def test_rejected_messages_cannot_reach_write() -> None:
    # Pin one known pair here. Node separately checks both fixture signatures.
    token: str = json.loads(VECTORS.read_text(encoding="utf-8"))["messages"]["P1"][
        "token"
    ]
    body_field, sig_field = token.split(".")

    def matches(body: bytes, signature: bytes) -> bool:
        return encode_envelope(body, signature) == token

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE accepted (body BLOB)")

        def record(raw: str) -> None:
            body = verify_envelope(raw, matches)
            db.execute("INSERT INTO accepted VALUES (?)", (body,))

        for bad in (
            token + "=",
            token + ".extra",
            token[:-4],
            body_field[:-2] + "." + sig_field,
        ):
            with pytest.raises(EnvelopeError):
                record(bad)
        assert db.total_changes == 0
        record(token)
        assert db.total_changes == 1
