"""Liveness probe for the IAM-protected HTTP API."""


def health(event: object, context: object) -> dict[str, object]:
    """Reject calls that did not pass through the expected API route."""
    if not isinstance(event, dict) or event.get("routeKey") != "GET /health":
        return {"statusCode": 404, "body": "Unknown route"}
    return {"statusCode": 200, "body": "ember-relay:ok"}
