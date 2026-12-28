"""Every known device, with the names that its integration gives to the entities."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vitalsink.metrics import METRICS
from custom_components.vitalsink.presets import load, machines
from custom_components.vitalsink.suggest import entities_for_values

PRESETS = {preset.id: preset for preset in load()}
VALUES = {key: preset for key, preset in PRESETS.items() if preset.kind == "values"}


@pytest.mark.parametrize("name", VALUES)
@pytest.mark.parametrize("by_unique_id", [True, False])
async def test_values_of_a_known_device(hass, entity_registry, name, by_unique_id):
    preset = VALUES[name]
    owner = MockConfigEntry(domain=preset.integration)
    owner.add_to_hass(hass)
    expected = {}
    for i, (key, metric) in enumerate(preset.metrics.items()):
        entity = entity_registry.async_get_or_create(
            "sensor",
            preset.integration,
            f"device_{key}" if by_unique_id else str(i),
            config_entry=owner,
            translation_key=None if by_unique_id else key,
            suggested_object_id=f"something_{i}",
        )
        unit = next(iter(METRICS[metric or "weight"].units))
        hass.states.async_set(entity.entity_id, "36", {"unit_of_measurement": unit})
        if metric:
            expected[entity.entity_id] = metric
    offered = entities_for_values(hass, PRESETS.values(), everything=False)
    assert {entity: fit.metric for entity, fit in offered.items()} == expected


def test_only_workouts_are_machines(hass):
    assert machines(hass, PRESETS.values()) == {}
    assert {p.id for p in PRESETS.values() if p.kind == "workout"} == {"ftms", "king_smith"}
