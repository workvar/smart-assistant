"""Access to the Services container from a resolver."""
from __future__ import annotations

from strawberry.types import Info

from ..services import Services


def services(info: Info) -> Services:
    return info.context["request"].app.state.services
