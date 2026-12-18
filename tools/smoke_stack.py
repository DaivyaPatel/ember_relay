"""Produce a self-contained console template from the checked SAM build."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package(root: Path) -> Path:
    source = root / "infra"
    handler = (source / "smoke/index.py").read_text(encoding="utf-8")
    built = (root / ".aws-sam/build/Smoke/index.py").read_text(encoding="utf-8")
    if not handler.strip() or built != handler:
        raise ValueError("Rebuild the health function before packaging")
    template = json.loads((source / "template.json").read_text(encoding="utf-8"))
    function = template["Resources"]["Smoke"]["Properties"]
    if function.pop("CodeUri") != "smoke/" or function["Handler"] != "index.health":
        raise ValueError("Unexpected smoke function source")
    function["InlineCode"] = built
    destination = root / "dist/ember-relay.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
    return destination


if __name__ == "__main__":
    print(package(ROOT))
