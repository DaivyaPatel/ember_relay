import ast
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    "cloud": ROOT / "apps/cloud",
    "desk": ROOT / "apps/desk",
    "protocol": ROOT / "packages/protocol",
}


def forbidden_imports(source: str, role: str) -> set[str]:
    blocked = {f"basera_{other}" for other in PROJECTS.keys() - {role, "protocol"}}
    if role != "desk":
        blocked.update({"cv2", "pyzbar", "fastapi", "numpy"})
    blocked.update({"apps", "tools", "tests", "packages"})
    imports: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            imports.add(node.module)
    return {name for name in imports if name.split(".")[0] in blocked}


@pytest.mark.parametrize("role", PROJECTS)
def test_package_boundaries(role: str) -> None:
    project = PROJECTS[role]
    sources = list((project / "src").rglob("*.py"))
    assert sources
    for source in sources:
        assert not forbidden_imports(source.read_text(encoding="utf8"), role), source

    metadata = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf8"))
    dependencies = {
        canonicalize_name(Requirement(spec).name)
        for spec in metadata["project"]["dependencies"]
    }
    expected = set() if role == "protocol" else {"basera-protocol"}
    assert {name for name in dependencies if name.startswith("basera-")} == expected
    if role != "desk":
        assert not dependencies.intersection(
            {
                "fastapi",
                "pyzbar",
                "numpy",
                "opencv-python",
                "opencv-python-headless",
                "opencv-contrib-python",
                "opencv-contrib-python-headless",
            }
        )


@pytest.mark.parametrize(
    ("role", "source"),
    [
        ("cloud", "import os, basera_desk.handlers as local"),
        ("desk", "from basera_cloud import handlers"),
        ("protocol", "def lazy(): import basera_desk"),
        ("cloud", "from pyzbar.pyzbar import decode"),
        ("cloud", "from apps.desk.src.basera_desk import handlers"),
        ("protocol", "import tools.runner"),
        ("cloud", "import numpy"),
    ],
)
def test_invalid_import_is_detected(role: str, source: str) -> None:
    assert forbidden_imports(source, role)


def test_shared_contract_allowed() -> None:
    assert not forbidden_imports(
        "from basera_protocol import PROTOCOL_VERSION", "cloud"
    )
