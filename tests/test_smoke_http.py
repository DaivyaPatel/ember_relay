import pytest

from tools.smoke_http import verify


@pytest.mark.parametrize(
    "api_id", ["", "a" * 11, "https://example.com", "123456789/", "123456789@"]
)
def test_invalid_host(api_id: str) -> None:
    with pytest.raises(ValueError):
        verify(api_id, lambda *_: pytest.fail("Unexpected request"))


@pytest.mark.parametrize("status", [200, 301, 404, 500])
def test_fail_before_signing(status: int) -> None:
    def get(host: str, signed: bool) -> tuple[int, bytes]:
        assert not signed
        return status, b""

    with pytest.raises(RuntimeError, match="unsigned"):
        verify("testabcd12", get)


@pytest.mark.parametrize(
    "reply", [(200, b"unrelated"), (403, b""), (200, b"ember-relay:ok")]
)
def test_signed_response(reply: tuple[int, bytes]) -> None:
    calls: list[bool] = []

    def get(host: str, signed: bool) -> tuple[int, bytes]:
        assert host == "testabcd12.execute-api.ap-south-1.amazonaws.com"
        calls.append(signed)
        return reply if signed else (403, b"")

    if reply[1] == b"ember-relay:ok":
        verify("testabcd12", get)
    else:
        with pytest.raises(RuntimeError, match="signed response"):
            verify("testabcd12", get)
    assert calls == [False, True]
