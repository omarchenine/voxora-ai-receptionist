"""LiveKit room naming shared by the API (token minting) and the worker.

A room name encodes the tenant so the worker can resolve the business *before*
it builds the agent. The slug is always lowercase ``[a-z0-9-]``, so ``:`` is a
safe delimiter. Example: ``voxora:elite-barber-studio:9f3c1a2b70``.
"""

from __future__ import annotations

import uuid

ROOM_PREFIX = "voxora"
_ROOM_SEP = ":"


def make_room_name(slug: str) -> str:
    """A unique room name for one customer session with ``slug``."""
    return f"{ROOM_PREFIX}{_ROOM_SEP}{slug}{_ROOM_SEP}{uuid.uuid4().hex[:10]}"


def slug_from_room(room_name: str) -> str | None:
    """Recover the business slug from a room name, or ``None`` if it isn't ours."""
    parts = room_name.split(_ROOM_SEP)
    if len(parts) >= 2 and parts[0] == ROOM_PREFIX and parts[1]:
        return parts[1]
    return None


__all__ = ["ROOM_PREFIX", "make_room_name", "slug_from_room"]
