"""What the entities have in common."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .runtime import Runtime
from .sources import WorkoutSource


class ServerEntity(Entity):
    """Tells about sending to one server."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: Runtime, key: str) -> None:
        """Belong to the config entry."""
        self.runtime = runtime
        self._attr_translation_key = key
        self._attr_unique_id = f"{runtime.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.entry.entry_id)},
            name=runtime.entry.title,
            manufacturer="vitalsink",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the queue."""
        self.runtime.listeners.append(self.async_write_ha_state)
        self.async_on_remove(lambda: self.runtime.listeners.remove(self.async_write_ha_state))


class WorkoutEntity(Entity):
    """Tells about one machine."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, source: WorkoutSource, key: str) -> None:
        """Belong to the subentry."""
        self.source = source
        self._attr_translation_key = key
        self._attr_unique_id = f"{source.subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, source.subentry.subentry_id)},
            name=source.name,
            manufacturer="vitalsink",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the machine."""
        self.source.listeners.append(self.async_write_ha_state)
        self.async_on_remove(lambda: self.source.listeners.remove(self.async_write_ha_state))
