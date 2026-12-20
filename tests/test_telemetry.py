import base64
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from relay.__main__ import sample
from relay.packet import Frame, Reading, decode, identity, public_bytes
from relay.receiver import handle, handler, ingest
from relay.storage import Collision, accept, capture, cloud_accept, replay


def test_transfer(tmp_path: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    public = public_bytes(key.public_key())
    out = tmp_path / "out.db"
    inbox = tmp_path / "in.db"
    readings = tuple(Reading(500 * (i + 1), 3500 + i, i) for i in range(32))
    frame, token = capture(out, key, 1100, readings)
    assert decode(token, public) == frame
    assert len(token) <= 512
    assert replay(out, public, 1) == (frame, token)
    newer, _ = capture(out, key, 1200, readings)
    assert newer.seq == 2
    assert accept(inbox, newer)[0]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(partial(accept, inbox), [frame] * 16))
    assert sum(new for new, _ in results) == 1
    assert len({ts for _, ts in results}) == 1
    post = partial(ingest, public=public, commit=partial(accept, inbox))
    assert post(frame.sign(key).encode())[0] == 200
    assert post(replace(frame, timestamp=4000).sign(key).encode())[0] == 409
    assert post(b"a" * 513)[0] == 413
    for bad in ("", "not-a-frame", "x" + token[1:], token[:-3]):
        assert post(bad.encode())[0] == 400
    with pytest.raises(ValueError):
        decode(
            token, public_bytes(ec.generate_private_key(ec.SECP256R1()).public_key())
        )
    assert handle("GET", "/", b"", public, partial(accept, inbox))["statusCode"] == 200


def test_live_counters() -> None:
    with (
        patch("relay.__main__.counters", side_effect=[(400, 350), (500, 375)]),
        patch("time.sleep"),
        patch("time.monotonic", side_effect=[1, 1.5]),
        patch.object(Path, "read_text", return_value="45250"),
    ):
        assert sample(1) == (Reading(500, 4525, 75),)


def test_bad_ranges() -> None:
    for rows in [(), (Reading(1, 0, 101),), (Reading(1, 0, 0),) * 2]:
        with pytest.raises(ValueError):
            Frame(b"a" * 8, 1, 1, rows).body()


def test_receiver_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    moto = pytest.importorskip("moto")
    boto = pytest.importorskip("boto3")
    key = ec.generate_private_key(ec.SECP256R1())
    public = public_bytes(key.public_key())
    frame = Frame(identity(public), 1, 1000, (Reading(501, 4321, 70),))
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("NODE_PUBLIC", base64.b64encode(public).decode())
    monkeypatch.setenv("FRAME_TABLE", "frames")
    with moto.mock_aws():
        table: Any = boto.resource("dynamodb").create_table(
            TableName="frames",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                dict(AttributeName="pk", KeyType="HASH"),
                dict(AttributeName="sk", KeyType="RANGE"),
            ],
            AttributeDefinitions=[
                dict(AttributeName=x, AttributeType="S") for x in ("pk", "sk")
            ],
        )
        event = dict(
            requestContext={"http": {"method": "POST"}},
            rawPath="/frames",
            body=frame.sign(key),
        )
        first = handler(event, None)
        again = handler(event, None)
        assert first["statusCode"] == 201 and again["statusCode"] == 200
        assert (
            json.loads(first["body"])["received"]
            == json.loads(again["body"])["received"]
        )
        with pytest.raises(Collision):
            cloud_accept(table, replace(frame, timestamp=1100))
        assert table.scan()["Count"] == 1


def test_delayed_frame_closes_gap(tmp_path: Path) -> None:
    from relay.storage import history

    key = ec.generate_private_key(ec.SECP256R1())
    db = tmp_path / "receive.db"
    frames = [
        capture(tmp_path / "send.db", key, 1000, (Reading(500, 4500, 30),))[0]
        for _ in range(3)
    ]
    accept(db, frames[2])
    assert "GAP   1..2" in history(db)[0]
    accept(db, frames[0])
    accept(db, frames[1])
    assert len(history(db)) == 3 and all("GAP" not in line for line in history(db))
