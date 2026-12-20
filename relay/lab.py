"""Reproducible console exercise using a temporary instrument."""

import time
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.asymmetric import ec

from .packet import Reading, public_bytes
from .receiver import ingest
from .storage import accept, capture, replay


def simulated() -> tuple[Reading, ...]:
    return tuple(
        Reading((i + 1) * 500, 4400 + load * 4, load)
        for i, load in enumerate([10, 17, 48, 82, 86, 60, 15, 9])
    )


def demonstrate() -> None:
    print("EMBER RELAY   /   E1   /   simulated instrument, local SQLite")
    with TemporaryDirectory() as temp:
        root = Path(temp)
        key = ec.generate_private_key(ec.SECP256R1())
        public = public_bytes(key.public_key())
        rows = simulated()
        frame, token = capture(root / "out.db", key, int(time.time() * 1000), rows)
        print(f"CAPTURE   node {frame.node.hex()}    sequence {frame.seq}")
        for r in rows:
            print(
                f"  {r.offset_ms:4d} ms    {r.temperature / 100:5.2f} C   {r.cpu:3d}%   "
                + "|" * (r.cpu // 3)
            )
        print(
            f"ENCODE    {len(rows)} readings   {len(frame.body())} signed bytes   {len(token)} transport characters"
        )
        print(f"OUTBOX    {frame.reference}   saved before transmission")
        _, second = replay(root / "out.db", public, frame.seq)
        for label, value, want in (
            ("DELIVER", token, 201),
            ("REPLAY", second, 200),
            (
                "ALTERED",
                token[:50] + ("A" if token[50] != "A" else "B") + token[51:],
                400,
            ),
        ):
            code, reply = ingest(
                value.encode(), public, lambda f: accept(root / "rx.db", f)
            )
            if code != want:
                raise RuntimeError("Unexpected receiver state")
            print(f"{label:9} {code}   {reply['state']}   {reply.get('ref', '')}")
        print("RESULT    1 unique frame   1 duplicate   1 invalid signature")
