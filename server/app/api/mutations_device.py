"""Mutations for settings and connected devices."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.scalars import JSON
from strawberry.types import Info

from ..device.protocol import msg
from ..settings import describe
from .context import services
from .types import SettingsPayload


@strawberry.type
class DeviceMutations:
    @strawberry.mutation(description="Partial update, e.g. {wake: {threshold: 0.6}}.")
    def update_settings(self, info: Info, patch: JSON) -> SettingsPayload:
        s = services(info)
        if not isinstance(patch, dict):
            raise ValueError("patch must be an object")
        current = s.settings.update(patch)
        if s.hub is not None:
            s.hub.refresh_detectors()
            if "device" in patch and "volume" in patch["device"]:
                for d in s.hub.all():
                    d.link.send(msg("volume", level=current.device.volume))
        return SettingsPayload(values=current.to_dict(), schema=describe())

    @strawberry.mutation(description="Make the device say something (speaker test).")
    async def device_say(self, info: Info, text: str, device_id: Optional[str] = None) -> bool:
        await services(info).hub.resolve(device_id).say(text)  # type: ignore[union-attr]
        return True

    @strawberry.mutation
    def reset_conversation(self, info: Info, device_id: Optional[str] = None) -> bool:
        services(info).hub.resolve(device_id).memory.clear()  # type: ignore[union-attr]
        return True
