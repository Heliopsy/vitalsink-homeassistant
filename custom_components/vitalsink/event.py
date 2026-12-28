"""Events for automations, for example a question on a phone."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_TYPES
from .entity import WorkoutEntity
from .runtime import VitalsinkEntry
from .sources import WorkoutSource

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VitalsinkEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add one event entity per machine."""
    for subentry_id, source in entry.runtime_data.sources.items():
        if isinstance(source, WorkoutSource):
            async_add_entities([WorkoutEvent(source, "workout")], config_subentry_id=subentry_id)


class WorkoutEvent(WorkoutEntity, EventEntity):
    """Fires when a workout ends, and when somebody says whose it was."""

    _attr_event_types = EVENT_TYPES

    async def async_added_to_hass(self) -> None:
        """Follow the machine."""
        await super().async_added_to_hass()
        self.source.event_listeners.append(self._happened)
        self.async_on_remove(lambda: self.source.event_listeners.remove(self._happened))

    @callback
    def _happened(self, event_type: str, data: dict[str, Any]) -> None:
        self._trigger_event(event_type, data)
        self.async_write_ha_state()
