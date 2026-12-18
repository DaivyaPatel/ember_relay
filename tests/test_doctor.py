import json
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from tools import doctor
from tools.runner import Output, Result


def test_storage_round_trip_and_cleanup(tmp_path: Path) -> None:
    existing = tmp_path / "real.db"
    existing.write_bytes(b"unchanged")
    assert doctor.storage(tmp_path).status == "ready"
    assert doctor.storage(tmp_path / "absent").status == "missing"
    assert doctor.storage(existing).status == "inaccessible"
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"unchanged"


def test_default_is_offline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with patch.object(
        doctor, "probe", return_value=doctor.Finding("tool", "ready")
    ) as probe:
        assert doctor.main(["--storage", str(tmp_path)]) == 0
    assert [call.args[0] for call in probe.call_args_list] == ["Node", "npm", "ZBar"]
    assert capsys.readouterr().out.count("untested") == 4


def test_missing_tools_block_core_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with patch("shutil.which", return_value=None):
        assert doctor.main(["--storage", str(tmp_path)]) == 1
    assert "Install Node" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (
            Result(
                1, Output("", False), Output("ModuleNotFoundError", False), "exited", 1
            ),
            "missing",
        ),
        (Result(0, Output("v1", False), Output("", False), "exited", 1), "mismatch"),
        (Result(1, Output("", False), Output("", False), "timeout", 1), "inaccessible"),
    ],
)
def test_probe_failures(result: Result, expected: str) -> None:
    with patch.object(doctor, "run", return_value=result):
        finding = doctor.probe("test", sys.executable, [], "Repair tool.", version="v2")
    assert finding.status == expected
    assert finding.action


def test_expired_session_is_private_and_optional(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_run(argv: list[str], **kwargs: object) -> Result:
        if "sts" in argv:
            return Result(
                1,
                Output("123456789012", False),
                Output("ExpiredToken: private-detail", False),
                "exited",
                1,
            )
        engines = json.loads((doctor.ROOT / "package.json").read_text())["engines"]
        versions = {"node": "v" + engines["node"], "npm": engines["npm"]}
        version = versions.get(Path(argv[0]).stem, "")
        return Result(0, Output(version, False), Output("", False), "exited", 1)

    with (
        patch.object(doctor, "run", side_effect=fake_run),
        patch("shutil.which", side_effect=lambda program: program),
    ):
        assert doctor.main(["--aws", "--storage", str(tmp_path)]) == 0
    report = capsys.readouterr().out
    assert "Refresh the expired AWS session" in report
    assert "123456789012" not in report and "private-detail" not in report


def test_optional_devices_do_not_block_core(tmp_path: Path) -> None:
    def unavailable(name: str, *args: object, **kwargs: object) -> doctor.Finding:
        if name in {"Camera", "ZBar", "Pi SSH port"}:
            return doctor.Finding(name, "inaccessible", "Check device.")
        return doctor.Finding(name, "ready")

    probe = Mock(side_effect=unavailable)
    with patch.object(doctor, "probe", probe):
        assert (
            doctor.main(
                ["--camera", "--pi", "test.invalid", "--storage", str(tmp_path)]
            )
            == 0
        )
    assert {"Camera", "Pi SSH port"} <= {call.args[0] for call in probe.call_args_list}
