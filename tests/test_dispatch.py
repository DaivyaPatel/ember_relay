from collections.abc import Iterator
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from ember_cloud.access import Principal, Sessions, Store
from ember_cloud.shift import Shift
from ember_protocol import ApprovedShift, Manifest
from ember_protocol.trust import TrustedKeys, fingerprint

ORIGIN = "https://staff.example"


class Site:
    def __init__(self, db: Any):
        self.now = 1000
        self.db = db
        self.cloud = ec.generate_private_key(ec.SECP256R1())
        self.desk = ec.generate_private_key(ec.SECP256R1())
        cloud, desk = (
            k.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            for k in (self.cloud, self.desk)
        )
        m = Manifest.new(
            cloud_fingerprint=fingerprint(cloud),
            desk_fingerprint=fingerprint(desk),
            rescue_id="R",
            walk_in_id="W",
        )
        active = ApprovedShift(manifest=m, cloud_digest=m.digest, desk_digest=m.digest)
        trust = TrustedKeys(
            active=active,
            cloud_spki=cloud,
            desk_spki=desk,
            confirmed_cloud=fingerprint(cloud),
            confirmed_desk=fingerprint(desk),
        )
        self.sessions = Sessions(
            Store(db, "ledger", lambda: self.now), ORIGIN, m.digest
        )
        self.shift = Shift(self.sessions, trust, "desk1")
        self.shift.register()

    def grant(self, role: str, actor: str = "desk1", team: str = "A") -> str:
        return self.sessions.issue(Principal(actor, role, team))

    def open(self) -> None:
        self.shift.ready(self.grant("desk"), ORIGIN, self.shift.m.digest)


@pytest.fixture
def site() -> Iterator[Site]:
    moto = pytest.importorskip("moto")
    boto = pytest.importorskip("boto3")
    with moto.mock_aws():
        db = boto.client(
            "dynamodb",
            region_name="ap-south-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        db.create_table(
            TableName="ledger",
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": k, "AttributeType": "S"} for k in ("pk", "sk")
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield Site(db)


def test_shift(site: Site) -> None:
    s = site.shift
    token = site.grant("desk")
    for bad, digest in [(site.grant("desk", "other"), s.m.digest), (token, "0" * 64)]:
        with pytest.raises(PermissionError):
            s.ready(bad, ORIGIN, digest)
    assert not s.fresh(s.store.read(s.key))
    s.ready(token, ORIGIN, s.m.digest)
    with pytest.raises(PermissionError):
        s.ready(token, ORIGIN, s.m.digest)
    for t in (1299, 1300, 1301):
        site.now = t
        assert s.fresh(s.store.read(s.key)) == (t < 1300)
    s.close(site.grant("control"), ORIGIN)
    with pytest.raises(site.db.exceptions.TransactionCanceledException):
        site.open()
    assert not s.fresh(s.store.read(s.key))
