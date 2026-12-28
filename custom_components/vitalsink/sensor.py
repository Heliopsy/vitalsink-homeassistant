"""Sensors about sending, not about health."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import ServerEntity, WorkoutEntity
from .outbox import Problem, when
from .runtime import Runtime, VitalsinkEntry
from .sources import WorkoutSource

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class _Description(SensorEntityDescription):
    value: Callable[[Runtime], datetime | int | str | None]


_SENSORS = (
    _Description(
        key="last_sent",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda runtime: when(runtime.outbox.last_sent),
    ),
    _Description(
        key="waiting",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda runtime: len(runtime.outbox),
    ),
    _Description(
        key="refused",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda runtime: len(runtime.outbox.refused),
    ),
    _Description(
        key="problem",
        device_class=SensorDeviceClass.ENUM,
        options=[str(problem) for problem in Problem],
        value=lambda runtime: str(runtime.sender.problem),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: VitalsinkEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    runtime = entry.runtime_data
    async_add_entities(ServerSensor(runtime, description) for description in _SENSORS)
    for subentry_id, source in runtime.sources.items():
        if isinstance(source, WorkoutSource):
            sensors: list[WorkoutEntity] = [StatusSensor(source, "status")]
            if source.shared:
                sensors.append(UnansweredSensor(source, "unanswered"))
            async_add_entities(sensors, config_subentry_id=subentry_id)


class ServerSensor(ServerEntity, SensorEntity):
    """One figure about sending."""

    entity_description: _Description
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime: Runtime, description: _Description) -> None:
        """Take the description."""
        super().__init__(runtime, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> datetime | int | str | None:
        """Return the figure."""
        return self.entity_description.value(self.runtime)


class StatusSensor(WorkoutEntity, SensorEntity):
    """Shows whether a workout is being recorded."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["idle", "running", "break"]  # noqa: RUF012

    @property
    def native_value(self) -> str:
        """Return the status."""
        return self.source.status


class UnansweredSensor(WorkoutEntity, SensorEntity):
    """Counts workouts of which nobody has said whose they are."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int:
        """Return the number."""
        return len(self.source.waiting)

    @property
    def extra_state_attributes(self) -> dict[str, datetime | int | None]:
        """Return when the oldest one was. The buttons are about that one."""
        oldest = self.source.waiting[0] if self.source.waiting else None
        return {
            "start": when(oldest["start"]) if oldest else None,
            "minutes": round((oldest["end"] - oldest["start"]) / 60) if oldest else None,
        }
