"""Local desk entry points."""

from basera_protocol import PROTOCOL_VERSION


def health() -> dict[str, str]:
    """Report process liveness independently of shift readiness."""
    return {"protocol": PROTOCOL_VERSION}
