"""Build a portable instrument zipapp and optionally the AWS receiver."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def add(out: ZipFile, name: str, data: bytes) -> None:
    info = ZipInfo(name)
    info.external_attr = 0o100644 << 16
    out.writestr(info, data, compress_type=ZIP_DEFLATED)


def build(wheels: Path, linux: Path | None) -> Path:
    dest = Path("dist/receiver.zip" if linux else "dist/ember.pyz")
    dest.parent.mkdir(exist_ok=True)
    sources = ["packages/protocol/src/ember_protocol", "relay"]
    if not linux:
        sources.append("apps/desk/src/ember_desk")
    with ZipFile(dest, "w") as out:
        for src in sources:
            for file in sorted(Path(src).glob("*.py")):
                if linux and file.name == "__main__.py":
                    continue
                add(
                    out,
                    file.relative_to(Path(src).parent).as_posix(),
                    file.read_bytes(),
                )
        add(out, "relay/courier.html", Path("relay/courier.html").read_bytes())
        if not linux:
            add(out, "__main__.py", b"from relay.__main__ import run\nrun()\n")
        lock = Path(
            "requirements/core.lock" if linux else "requirements/optical.lock"
        ).read_text()
        for dep in ("cryptography", "cffi", "pycparser") if linux else ("qrcode",):
            pin = next(
                line for line in lock.splitlines() if line.startswith(dep + "==")
            )
            version = pin.split()[0].split("==")[1]
            (wheel,) = (linux or wheels).glob(f"{dep}-{version}-*.whl")
            if linux and dep != "pycparser" and not wheel.name.endswith("x86_64.whl"):
                raise ValueError("Expected Linux x86_64 wheel")
            if (
                "--hash=sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest()
                not in pin
            ):
                raise ValueError("Unexpected wheel checksum")
            with ZipFile(wheel) as archive:
                for name in archive.namelist():
                    if not name.endswith("/"):
                        add(out, name, archive.read(name))
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheels", type=Path, default=Path(".runtime/optical"))
    parser.add_argument("--linux", type=Path)
    print(build(**vars(parser.parse_args())))
