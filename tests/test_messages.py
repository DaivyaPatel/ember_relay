import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from basera_protocol import (
    ApprovedShift,
    Manifest,
    MessageError,
    Position,
    ReviewReason,
    encode_envelope,
    verify_pass,
    verify_receipt,
)

from tools.fixtures import VECTORS, trial

TICKET = "0123456789abcdef01234567"
FIELDS = ["P1", "DEMO7", "012345abcdef", "R1", TICKET]


def _approve(manifest: Manifest) -> ApprovedShift:
    return ApprovedShift(
        manifest=manifest, cloud_digest=manifest.digest, desk_digest=manifest.digest
    )


@pytest.fixture
def active() -> ApprovedShift:
    manifest = Manifest(
        site="DEMO7",
        shift=FIELDS[2],
        cloud_fingerprint="a" * 64,
        desk_fingerprint="b" * 64,
        positions=(Position("R1", "cloud", "BED-1"), Position("W1", "desk", "BED-2")),
    )
    return _approve(manifest)


def _token(fields: object) -> str:
    return encode_envelope(json.dumps(fields, separators=(",", ":")).encode(), b"stub")


def test_reference_handoff(tmp_path: Path) -> None:
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    messages = vectors["messages"]
    with trial(vectors["seed"], root=tmp_path, mode="test") as case:
        active = _approve(case.manifest)

        # Node verifies the signatures independently. Pin each exact pair here.
        def cloud(body: bytes, signature: bytes) -> bool:
            expected: str = messages["P1"]["token"]
            return encode_envelope(body, signature) == expected

        def desk(body: bytes, signature: bytes) -> bool:
            expected: str = messages["A1"]["token"]
            return encode_envelope(body, signature) == expected

        claim = verify_pass(messages["P1"]["token"], active=active, verify_cloud=cloud)
        receipt = verify_receipt(
            messages["A1"]["token"],
            active=active,
            verify_desk=desk,
            expected_ticket=case.ticket,
        )
        assert (claim.kind, receipt.kind) == ("P1", "A1")
        assert claim.site == receipt.site == case.manifest.site
        assert claim.shift == receipt.shift == case.manifest.shift
        assert claim.slot == receipt.slot == "R1"
        assert claim.ticket == receipt.ticket == case.ticket


@pytest.mark.parametrize(
    "fields",
    [
        None,
        {},
        FIELDS[:-1],
        [*FIELDS, "extra"],
        [FIELDS],
        [*FIELDS[:-1], [TICKET]],
        [*FIELDS[:-1], 123],
        [*FIELDS[:-1], True],
        [*FIELDS[:-1], None],
        [*FIELDS[:-1], {"id": TICKET}],
    ],
)
def test_exactly_five_strings(active: ApprovedShift, fields: object) -> None:
    with pytest.raises(MessageError) as error:
        verify_pass(_token(fields), active=active, verify_cloud=Mock(return_value=True))
    assert error.value.reason is ReviewReason.INVALID_BODY


@pytest.mark.parametrize(
    "body",
    [
        b"\xff",
        b"[",
        b"null",
        json.dumps(FIELDS).encode(),
        json.dumps(FIELDS).encode("utf-16"),
        b"[] trailing",
    ],
)
def test_invalid_or_noncompact_json(active: ApprovedShift, body: bytes) -> None:
    with pytest.raises(MessageError) as error:
        verify_pass(
            encode_envelope(body, b"stub"),
            active=active,
            verify_cloud=Mock(return_value=True),
        )
    assert error.value.reason is ReviewReason.INVALID_BODY


@pytest.mark.parametrize(
    ("index", "value", "reason"),
    [
        (0, "A1", "wrong_kind"),
        (0, "P2", "wrong_kind"),
        (1, "OTHER", "wrong_site"),
        (2, "000000000000", "wrong_shift"),
        (3, "W1", "wrong_slot"),
        (3, "R2", "wrong_slot"),
        (4, TICKET.upper(), "invalid_ticket"),
        (4, TICKET[:-1], "invalid_ticket"),
        (4, TICKET + "0", "invalid_ticket"),
        (4, "g" * 24, "invalid_ticket"),
        (4, TICKET + "\n", "invalid_ticket"),
    ],
)
def test_wrong_context(
    active: ApprovedShift, index: int, value: str, reason: str
) -> None:
    fields = FIELDS.copy()
    fields[index] = value
    token = _token(fields)
    with pytest.raises(MessageError) as error:
        verify_pass(token, active=active, verify_cloud=Mock(return_value=True))
    assert str(error.value) == reason
    assert token not in repr(error.value)


@pytest.mark.parametrize(
    ("kind", "ticket", "reason"),
    [
        ("P1", TICKET, "wrong_kind"),
        ("A2", TICKET, "wrong_kind"),
        ("A1", "a" * 24, "ticket_mismatch"),
    ],
)
def test_receipt_requires_correct_ticket_and_kind(
    active: ApprovedShift, kind: str, ticket: str, reason: str
) -> None:
    with pytest.raises(MessageError) as error:
        verify_receipt(
            _token([kind, *FIELDS[1:]]),
            active=active,
            verify_desk=Mock(return_value=True),
            expected_ticket=ticket,
        )
    assert str(error.value) == reason


def test_rejected_messages_never_reach_json(active: ApprovedShift) -> None:
    raw = _token(FIELDS)
    with patch("json.loads") as parser:
        for token, verifier, reason in [
            ("bad", Mock(return_value=True), ReviewReason.UNVERIFIED),
            (raw, Mock(return_value=False), ReviewReason.UNVERIFIED),
            (raw, Mock(side_effect=RuntimeError(raw)), ReviewReason.VERIFIER_ERROR),
        ]:
            with pytest.raises(MessageError) as error:
                verify_pass(token, active=active, verify_cloud=verifier)
            assert error.value.reason is reason
            assert raw not in repr(error.value)
        parser.assert_not_called()
