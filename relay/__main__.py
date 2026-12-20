"""Optical instrument CLI."""

import argparse
import getpass
import os
import sys
import time
from importlib import import_module
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .packet import Reading, identity, public_bytes
from .receiver import serve
from .storage import capture, replay


def counters() -> tuple[int, int]:
    parts = Path("/proc/stat").read_text().splitlines()[0].split()
    if parts[0] != "cpu" or len(parts) < 9:
        raise ValueError("Missing Linux CPU counters")
    ticks = list(map(int, parts[1:9]))
    return sum(ticks), ticks[3] + ticks[4]


def sample(count: int) -> tuple[Reading, ...]:
    if not 1 <= count <= 32:
        raise ValueError("Choose 1 to 32 samples")
    start = time.monotonic()
    total, idle = counters()
    result = []
    for _ in range(count):
        time.sleep(0.5)
        t, i = counters()
        if t <= total:
            raise ValueError("CPU counters stalled")
        percent = round(100 * (1 - (i - idle) / (t - total)))
        temperature = round(
            int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 10
        )
        ms = round((time.monotonic() - start) * 1000)
        reading = Reading(ms, temperature, percent)
        reading.pack()
        result.append(reading)
        print(
            f"  +{ms:5} ms   {temperature / 100:6.2f} C    {percent:3}% CPU", flush=True
        )
        total, idle = t, i
    return tuple(result)


def qr(url: str) -> None:
    maker = import_module("qrcode")
    symbol = maker.QRCode(border=4, error_correction=maker.constants.ERROR_CORRECT_M)
    symbol.add_data(url, optimize=0)
    grid = symbol.get_matrix()
    width = len(grid)
    print(f"QR {width} modules including quiet zone. Zoom out if it wraps.")
    for i in range(0, width, 2):
        below = grid[i + 1] if i + 1 < width else [False] * width
        print(
            "\033[30;107m"
            + "".join(
                " ▄▀█"[2 * int(a) + int(b)] for a, b in zip(grid[i], below, strict=True)
            )
            + "\033[0m"
        )


def destination(origin: str) -> str:
    u = urlsplit(origin)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
        or u.path not in ("", "/")
        or u.query
        or u.fragment
    ):
        raise ValueError("Use the receiver origin only")
    return origin.rstrip("/")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ember", description="Signed optical telemetry"
    )
    parser.add_argument("--home", type=Path, default=Path.home() / "ember-node")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("demo", help="Run an isolated integrity and replay test")
    bench = sub.add_parser(
        "bench", help="Display a synthetic QR and start a temporary phone receiver"
    )
    bench.add_argument(
        "--bind", required=True, help="Laptop IPv4 address reachable by the phone"
    )
    bench.add_argument("--port", type=int, default=8787)
    report = sub.add_parser(
        "history", help="Inspect the persisted receiver and report missing sequences"
    )
    report.add_argument("--db", type=Path, default=Path("telemetry.sqlite"))
    for name in ("capture", "replay"):
        p = sub.add_parser(name)
        p.add_argument("origin", type=destination)
        if name == "capture":
            p.add_argument(
                "--passphrase-file",
                type=Path,
                help="Owner-only POSIX credential file for scheduled capture",
            )
            p.add_argument("--count", type=int, default=8)
        else:
            p.add_argument("seq", type=int)
    p = sub.add_parser("listen")
    p.add_argument("public", type=Path)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--db", type=Path, default=Path("telemetry.sqlite"))
    args = parser.parse_args()
    if args.cmd == "demo":
        from .lab import demonstrate

        demonstrate()
        return
    if args.cmd == "history":
        from .storage import history

        for line in history(args.db):
            print(line)
        return
    if args.cmd == "bench":
        from ipaddress import IPv4Address
        from tempfile import TemporaryDirectory

        from .lab import simulated

        ip = IPv4Address(args.bind)
        if ip.is_unspecified or ip.is_multicast or not ip.is_private:
            raise ValueError("Choose a private interface address")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bench_key = ec.generate_private_key(ec.SECP256R1())
            frame, token = capture(
                root / "out.db", bench_key, int(time.time() * 1000), simulated()
            )
            print(
                f"BENCH   synthetic trace   {frame.reference}   scan twice to test replay"
            )
            qr(f"http://{ip}:{args.port}/#" + token)
            serve(
                str(ip), args.port, root / "rx.db", public_bytes(bench_key.public_key())
            )
        return
    root = args.home
    if args.cmd == "listen":
        public = args.public.read_bytes()
        print("Pinned node", identity(public).hex())
        serve(args.bind, args.port, args.db, public)
        return
    if args.cmd == "init":
        from .keys import provision

        password = getpass.getpass("New instrument passphrase: ")
        if not password.strip() or getpass.getpass("Repeat: ") != password:
            raise ValueError("Passphrases do not match")
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        public = provision(root / "keys", password.encode())
        (root / "desk.der").write_bytes(public)
        print("Node", identity(public).hex(), "public file", root / "desk.der")
        return
    public = (root / "desk.der").read_bytes()
    path = root / "telemetry.sqlite"
    if args.cmd == "capture":
        from .keys import passphrase_file, read_key

        key = serialization.load_pem_private_key(
            read_key(root / "keys"),
            passphrase_file(args.passphrase_file)
            if args.passphrase_file is not None
            else getpass.getpass("Instrument passphrase: ").encode(),
        )
        if (
            not isinstance(key, ec.EllipticCurvePrivateKey)
            or public_bytes(key.public_key()) != public
        ):
            raise ValueError("Instrument key mismatch")
        stamp = int(time.time() * 1000)
        frame, token = capture(path, key, stamp, sample(args.count))
    else:
        frame, token = replay(path, public, args.seq)
    print(
        f"E1   seq {frame.seq}   ref {frame.reference}   {len(frame.body())} bytes   {len(token)} encoded characters"
    )
    qr(args.origin + "/#" + token)


def run() -> None:
    if os.name != "nt":
        os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        sys.exit(
            "Stopped: "
            + (str(e) if isinstance(e, ValueError | OSError) else type(e).__name__)
        )


if __name__ == "__main__":
    run()
