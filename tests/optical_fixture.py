"""Disposable signed capture and live loopback server for the browser test."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from cryptography.hazmat.primitives.asymmetric import ec

from relay.__main__ import qr
from relay.packet import Reading, public_bytes
from relay.receiver import serve
from relay.storage import capture


def main() -> None:
    if "ember.pyz" not in str(sys.modules["relay"].__file__):
        raise RuntimeError("Build dist/ember.pyz first")
    with TemporaryDirectory() as tmp:
        key = ec.generate_private_key(ec.SECP256R1())
        public = public_bytes(key.public_key())
        root = Path(tmp)
        frame, token = capture(
            root / "tx.db",
            key,
            1234567890000,
            tuple(Reading(500 * (n + 1), 4500 + n * 10, n * 10) for n in range(8)),
        )
        print(json.dumps(dict(ref=frame.reference, token=token)))
        qr("http://127.0.0.1:18787/#" + token)
        print("ENDQR", flush=True)
        Thread(
            target=serve, args=("127.0.0.1", 18787, root / "rx.db", public), daemon=True
        ).start()
        sys.stdin.readline()


if __name__ == "__main__":
    main()
