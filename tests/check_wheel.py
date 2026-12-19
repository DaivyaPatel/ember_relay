"""Run with isolated Python and site packages disabled."""

import sys
from importlib.resources import files
from importlib.util import find_spec
from pathlib import Path


def block_network(event: str, args: tuple[object, ...]) -> None:
    if event.startswith("socket."):
        raise RuntimeError(f"Unexpected network access: {event}")


def main(role: str) -> None:
    if not (sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Use python -I -S")
    other = {"cloud": "desk", "desk": "cloud"}[role]
    for package in (role, "protocol"):
        (wheel,) = Path("dist").glob(f"ember_{package}-*.whl")
        sys.path.insert(0, str(wheel.resolve()))

    sys.addaudithook(block_network)
    assert find_spec(f"ember_{other}") is None
    assert find_spec("tools") is None
    assert find_spec("ember_protocol.signatures") is not None
    assert find_spec("ember_protocol.trust") is not None
    assert find_spec(f"ember_{role}.signing") is not None
    from ember_protocol import PROTOCOL_VERSION

    if role == "cloud":
        assert find_spec("ember_cloud.api") is not None
        from ember_cloud import handlers as cloud

        assert cloud.health({}, None) == {"statusCode": 200, "body": PROTOCOL_VERSION}
    else:
        assert find_spec("ember_desk.provision") is not None
        assert find_spec("ember_desk.server") is not None
        assets = files("ember_desk")
        assert b"/desk.js" in assets.joinpath("desk.html").read_bytes()
        assert b"/desk/" in assets.joinpath("desk.js").read_bytes()
        if assets.joinpath("dist", "index.html").is_file():
            assert b"/shift.js" in assets.joinpath("dist", "index.html").read_bytes()
            assert assets.joinpath("dist", "shift.js").is_file()
        from ember_desk import handlers as desk

        assert desk.health() == {"protocol": PROTOCOL_VERSION}


if __name__ == "__main__":
    main(sys.argv[1])
