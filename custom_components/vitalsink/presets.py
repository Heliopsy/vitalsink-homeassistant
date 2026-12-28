"""Known devices, described in the JSON files in presets/."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_FOLDER = Path(__file__).parent / "presets"
_KEY: HassKey[list[Preset]] = HassKey(f"{DOMAIN}_presets")


@dataclass(frozen=True)
class Preset:
    """How the entities of one integration are to be read."""

    id: str
    name: str
    integration: str
    kind: str
    activity: str | None = None
    counters_per_workout: bool = True
    roles: dict[str, str] = field(default_factory=dict)
    active: list[str] = field(default_factory=list)
    paused: list[str] = field(default_factory=list)
    metrics: dict[str, str | None] = field(default_factory=dict)


def load() -> list[Preset]:
    """Read all presets. Blocks."""
    presets = []
    for path in sorted(_FOLDER.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("source")
        data.pop("read_version")
        presets.append(Preset(**data))
    return presets


async def async_presets(hass: HomeAssistant) -> list[Preset]:
    """Return all presets. They are read only once."""
    if _KEY not in hass.data:
        hass.data[_KEY] = await hass.async_add_executor_job(load)
    return hass.data[_KEY]


def matches(entity: er.RegistryEntry, key: str) -> bool:
    """Tell if an entity is the one that a preset names."""
    if entity.translation_key == key:
        return True
    return any(entity.unique_id.endswith(f"{mark}{key}") for mark in "-_")


def metric_hint(presets: Iterable[Preset], entity: er.RegistryEntry) -> tuple[bool, str | None]:
    """Return whether a preset knows the entity, and the metric. None means: do not offer it."""
    for preset in presets:
        if preset.integration != entity.platform:
            continue
        # What a machine counts belongs to its workouts, not to single values.
        metrics = {**dict.fromkeys(preset.roles.values()), **preset.metrics}
        # The longest name first, because "weight" also ends "real_time_weight".
        for key in sorted(metrics, key=len, reverse=True):
            if matches(entity, key):
                return True, metrics[key]
    return False, None


def roles_of(preset: Preset, entities: Iterable[er.RegistryEntry]) -> dict[str, str]:
    """Return the entity for each role of a machine."""
    entities = [entity for entity in entities if entity.platform == preset.integration]
    found = {}
    for role, key in preset.roles.items():
        for entity in entities:
            if entity.domain == "sensor" and not entity.disabled and matches(entity, key):
                found[role] = entity.entity_id
                break
    return found


def machines(hass: HomeAssistant, presets: Iterable[Preset]) -> dict[str, tuple[Preset, str]]:
    """Return the known machines of this home: device id to preset and name."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    found = {}
    for preset in presets:
        if preset.kind != "workout":
            continue
        for entry in hass.config_entries.async_entries(preset.integration):
            for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
                device = devices.async_get(entity.device_id) if entity.device_id else None
                if device and device.id not in found:
                    name = device.name_by_user or device.name or preset.name
                    found[device.id] = (preset, name)
    return found
