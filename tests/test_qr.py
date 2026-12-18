import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from basera_protocol import ApprovedShift, Manifest, verify_pass, verify_receipt
from basera_protocol.signatures import verifier

from tools import qr_images
from tools.qr import generate


def test_public_corpus_has_matching_signed_pairs(tmp_path: Path) -> None:
    cases = generate(tmp_path)
    assert len(cases) == len(set(cases.values())) == 200
    manifest = Manifest.from_json((tmp_path / "manifest.json").read_bytes())
    active = ApprovedShift(
        manifest=manifest, cloud_digest=manifest.digest, desk_digest=manifest.digest
    )
    cloud = verifier(active, "P1", (tmp_path / "P1.der").read_bytes())
    desk = verifier(active, "A1", (tmp_path / "A1.der").read_bytes())
    tickets = set()
    for index in range(100):
        claim = verify_pass(cases[f"P1-{index:03}"], active=active, verify_cloud=cloud)
        arrival = verify_receipt(
            cases[f"A1-{index:03}"],
            active=active,
            verify_desk=desk,
            expected_ticket=claim.ticket,
        )
        assert claim.handoff_id == arrival.handoff_id
        tickets.add(claim.ticket)
    assert len(tickets) == 100
    assert {p.name for p in tmp_path.iterdir()} == {"manifest.json", "P1.der", "A1.der"}


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ([], "unreadable"),
        ([b"abc", b"abc"], "ambiguous"),
        ([b"abd"], "byte_mismatch"),
        ([b"abc\n"], "byte_mismatch"),
        ([b"abc"], "exact"),
    ],
)
def test_decode_requires_one_exact_result(codes: list[bytes], expected: str) -> None:
    assert qr_images.classify(b"abc", codes) == expected


def test_failed_encodes_are_counted_without_exposing_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    inputs = {"P1-000": "sample-secret", "A1-000": "another-secret"}
    Path("inputs.json").write_text(json.dumps(inputs))
    cv = Mock()
    cv.__version__ = "test"
    cv.QRCodeEncoder_create.side_effect = ValueError("sample-secret")
    monkeypatch.setattr(qr_images, "import_module", lambda name: cv)
    qr_images.main()
    raw = Path("report.json").read_text()
    assert "secret" not in raw
    report = json.loads(raw)
    assert report["camera_attempts"] == 0
    assert report["source"] == "synthetic_png"
    assert set(report["cases"]) == set(inputs)
    for row in report["cases"].values():
        assert (row["result"], row["stage"], row["error"]) == (
            "error",
            "encode",
            "ValueError",
        )
