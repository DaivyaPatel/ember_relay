import json
import re
import sys
from pathlib import Path

import pytest
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]


def test_toolchains() -> None:
    assert (ROOT / ".python-version").read_text().strip() == ".".join(
        map(str, sys.version_info[:3])
    )
    package = json.loads((ROOT / "package.json").read_text())
    lock = json.loads((ROOT / "package-lock.json").read_text())
    engines = package["engines"]
    assert engines == lock["packages"][""]["engines"]
    assert engines["node"] == (ROOT / ".nvmrc").read_text().strip()
    assert package["packageManager"] == "npm@" + engines["npm"]


def locked_names(content: str) -> set[str]:
    names: set[str] = set()
    for line in content.splitlines():
        match = re.fullmatch(
            r"([\w.-]+)==([\d.]+)(?: --hash=sha256:[a-f0-9]{64})+", line
        )
        if not match or canonicalize_name(match[1]) in names:
            raise ValueError(line)
        Version(match[2])
        names.add(canonicalize_name(match[1], validate=True))
    return names


def test_camera_is_separate() -> None:
    core = locked_names((ROOT / "requirements/core.lock").read_text())
    camera = locked_names((ROOT / "requirements/camera.lock").read_text())
    assert {"ruff", "mypy", "pytest", "setuptools", "wheel"} <= core
    assert {"opencv-python-headless", "numpy", "pyzbar"} <= camera
    assert core.isdisjoint(camera)


@pytest.mark.parametrize(
    "line",
    [
        "pkg>=1",
        "pkg==1",
        "pkg==1 --hash=sha256:abc",
        "pkg==1..0 --hash=sha256:" + "a" * 64,
    ],
)
def test_reject_incomplete_lock(line: str) -> None:
    with pytest.raises(ValueError):
        locked_names(line)
