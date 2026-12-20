import base64
from typing import Any
from unittest.mock import Mock

import pytest
from ember_cloud.access import Store
from ember_cloud.runtime import service
from test_dispatch import Site, create_table

from tools.demo_operator import check, issue, validate


def test_register_and_grant() -> None:
    moto = pytest.importorskip("moto")
    boto = pytest.importorskip("boto3")
    with moto.mock_aws():
        aws = boto.Session(
            region_name="ap-south-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        db = aws.client("dynamodb")
        create_table(db, "other")
        create_table(db, "demo")
        site = Site(db, "other")
        trust = site.shift.trust
        config = dict(
            manifest=site.shift.m.canonical_bytes().decode(),
            desk=base64.b64encode(trust.desk_spki).decode(),
            digest=site.shift.m.digest,
        )
        with pytest.raises(ValueError):
            validate(config, trust.desk_spki)
        expected = validate(config, trust.cloud_spki)
        table: Any = aws.resource("dynamodb").Table("demo")
        assert check(table, expected, True) == "WAITING"
        assert check(table, expected, True) == "WAITING"
        with pytest.raises(ValueError):
            check(table, dict(expected, shiftId="different"), True)
        origin = "https://staff.example"
        app = service(Store(db, "demo"), Mock(), "key", origin)
        for role, op in (
            ("dispatch", "claim"),
            ("control", "status"),
            ("relay", "pass"),
            ("delivery", "receipt"),
        ):
            grant = issue(table, expected, role, "A")
            assert app.shift.sessions.authorize(grant, origin, op).role == role
        app.shift.ready(issue(table, expected, "desk", "A"), origin, expected["digest"])
        assert check(table, expected, True) == "OPEN"
