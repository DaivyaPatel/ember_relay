"""Public wire contract shared by the desk and dispatch."""

from typing import Final

from .manifest import ApprovedShift, Manifest, Position

__all__ = ["PROTOCOL_VERSION", "ApprovedShift", "Manifest", "Position"]

PROTOCOL_VERSION: Final = "1"
