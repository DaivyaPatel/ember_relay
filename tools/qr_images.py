"""Camera-environment worker for clean bitmap round trips only."""

import json
from importlib import import_module
from pathlib import Path

QUIET_MODULES = 4
SCALE = 9


def classify(expected: bytes, decoded: list[bytes]) -> str:
    if not decoded:
        return "unreadable"
    if len(decoded) != 1:
        return "ambiguous"
    return "exact" if decoded[0] == expected else "byte_mismatch"


def main() -> None:
    cv = import_module("cv2")
    zbar = import_module("pyzbar.pyzbar")
    cases: dict[str, str] = json.loads(Path("inputs.json").read_text(encoding="ascii"))
    results: dict[str, dict[str, object]] = {}
    for name, text in cases.items():
        if not name.isascii() or not name.replace("-", "").isalnum():
            raise ValueError("Invalid image identifier")
        row: dict[str, object] = {"bytes": len(text)}
        results[name] = row
        stage = "encode"
        try:
            matrix = cv.QRCodeEncoder_create().encode(text)
            padded = cv.copyMakeBorder(
                matrix, *([QUIET_MODULES] * 4), cv.BORDER_CONSTANT, value=255
            )
            bitmap = cv.resize(
                padded, None, fx=SCALE, fy=SCALE, interpolation=cv.INTER_NEAREST
            )
            stage = "png"
            ok, png = cv.imencode(".png", bitmap)
            if not ok:
                raise ValueError("PNG encoding failed")
            path = Path(f"{name}.png")
            path.write_bytes(png.tobytes())
            image = cv.imread(str(path), cv.IMREAD_GRAYSCALE)
            height, width = image.shape
            row["width"] = width
            stage = "quiet_zone"
            border = QUIET_MODULES * SCALE
            if width != height or any(
                edge.min() != 255
                for edge in (
                    image[:border],
                    image[-border:],
                    image[:, :border],
                    image[:, -border:],
                )
            ):
                raise ValueError("Quiet zone missing")
            stage = "decode"
            codes = zbar.decode(image, symbols=[zbar.ZBarSymbol.QRCODE])
            decoded = [bytes(code.data) for code in codes]
            row["decoded_lengths"] = [len(data) for data in decoded]
            row["result"] = classify(text.encode("ascii"), decoded)
        except Exception as error:
            row.update(result="error", stage=stage, error=type(error).__name__)
    report = {
        "source": "synthetic_png",
        "camera_attempts": 0,
        "opencv": cv.__version__,
        "scale": SCALE,
        "quiet_modules_added": QUIET_MODULES,
        "cases": results,
    }
    Path("report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
