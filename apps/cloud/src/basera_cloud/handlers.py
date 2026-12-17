"""API Gateway Lambda entry points."""

from basera_protocol import PROTOCOL_VERSION


def health(event: object, context: object) -> dict[str, object]:
    """Report process liveness without probing AWS resources."""
    return {"statusCode": 200, "body": PROTOCOL_VERSION}
