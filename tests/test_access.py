from unittest.mock import Mock

import pytest
from ember_cloud.access import Principal, Sessions, Store, session_key


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        ("dispatch", {"claim", "pass", "status"}),
        ("relay", {"pass", "receipt"}),
        ("control", {"status", "close"}),
        ("desk", {"ready"}),
    ],
)
def test_permissions(role: str, allowed: set[str]) -> None:
    db = Mock()
    now = 123
    store = Store(db, "test", lambda: now)
    origin = "https://staff.example"
    sessions = Sessions(store, origin, "a" * 64)
    actor = Principal("user", role, "A")
    token = sessions.issue(actor)
    item = db.put_item.call_args.kwargs["Item"]
    assert token not in str(item)
    db.get_item.return_value = {"Item": item}
    for operation in ("claim", "pass", "status", "receipt", "close", "ready", "other"):
        if operation in allowed:
            assert sessions.authorize(token, origin, operation) == actor
            db.get_item.assert_called_with(
                TableName="test", Key=session_key(token), ConsistentRead=True
            )
        else:
            with pytest.raises(PermissionError):
                sessions.authorize(token, origin, operation)
        for bad, url in (("", origin), (token, origin + ".wrong")):
            with pytest.raises(PermissionError):
                sessions.authorize(bad, url, operation)
    now += 59 if role == "desk" else 7199
    for operation in allowed:
        assert sessions.authorize(token, origin, operation) == actor
    now += 1
    for operation in allowed:
        with pytest.raises(PermissionError):
            sessions.authorize(token, origin, operation)
