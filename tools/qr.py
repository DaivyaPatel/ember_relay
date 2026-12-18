"""Generate a synthetic, signed QR image corpus without a camera or AWS."""

import hashlib
import json
from pathlib import Path
from tempfile import mkdtemp

from basera_protocol import ApprovedShift, Manifest, encode_envelope, verify_envelope
from basera_protocol.messages import Kind
from basera_protocol.signatures import signing_body, verifier
from basera_protocol.trust import fingerprint
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tools.doctor import CAMERA_PYTHON, ROOT
from tools.runner import run


def generate(folder: Path) -> dict[str, str]:
    kinds: tuple[Kind, Kind] = ("P1", "A1")
    keys = {kind: ec.generate_private_key(ec.SECP256R1()) for kind in kinds}
    public = {
        kind: key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        for kind, key in keys.items()
    }
    manifest = Manifest.new(
        cloud_fingerprint=fingerprint(public["P1"]),
        desk_fingerprint=fingerprint(public["A1"]),
        rescue_id="R",
        walk_in_id="W",
    )
    active = ApprovedShift(
        manifest=manifest, cloud_digest=manifest.digest, desk_digest=manifest.digest
    )
    (folder / "manifest.json").write_bytes(manifest.canonical_bytes())
    cases: dict[str, str] = {}
    for kind in kinds:
        (folder / f"{kind}.der").write_bytes(public[kind])
        check = verifier(active, kind, public[kind])
        for index in range(100):
            ticket = hashlib.sha256(f"qr-{index}".encode()).hexdigest()[:24]
            body = signing_body(active, kind, ticket)
            signature = keys[kind].sign(body, ec.ECDSA(hashes.SHA256()))
            token = encode_envelope(body, signature)
            verify_envelope(token, check)
            cases[f"{kind}-{index:03}"] = token
    return cases


def main() -> int:
    if not CAMERA_PYTHON.is_file():
        raise SystemExit("Install the camera environment before generating QR images.")
    folder = Path(mkdtemp(prefix="qr-", dir=ROOT / ".runtime"))
    print(f"Synthetic QR images only. Output {folder}", flush=True)
    cases = generate(folder)
    (folder / "inputs.json").write_text(json.dumps(cases), encoding="ascii")
    result = run(
        [str(CAMERA_PYTHON), "-I", str(ROOT / "tools/qr_images.py")],
        cwd=folder,
        timeout=120,
    )
    if result.reason != "exited" or result.returncode:
        print(
            f"Image worker failed ({result.reason}). Check native OpenCV and ZBar access."
        )
        return 1
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    rows = report["cases"]
    if set(rows) != set(cases):
        raise RuntimeError("Incomplete image report")
    passed = True
    for kind in ("P1", "A1"):
        names = [name for name in cases if name.startswith(kind)]
        matches = sum(rows[name]["result"] == "exact" for name in names)
        lengths = sorted({len(cases[name]) for name in names})
        print(f"{kind} {matches}/{len(names)} exact matches, byte lengths {lengths}")
        passed &= matches == len(names) == 100 and len(lengths) > 1
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
