import json
from pathlib import Path

import pytest

from custom_components.vitalsink.metrics import METRICS, Candidate, fitting, suggest

SCHEMA = json.loads((Path(__file__).parent / "generic-format.schema.json").read_text())


def test_every_metric_and_unit_is_accepted_by_vitalsink():
    reading = SCHEMA["$defs"]["reading"]
    # Newer versions of vitalsink have more. An older one would refuse those.
    assert set(METRICS) <= set(reading["properties"]["metric"]["enum"])
    for rule in reading["allOf"]:
        if "unit" not in rule["then"]["properties"]:
            continue
        for metric in set(METRICS) & set(rule["if"]["properties"]["metric"]["enum"]):
            units = set(METRICS[metric].units.values())
            assert units <= set(rule["then"]["properties"]["unit"]["enum"]), metric


@pytest.mark.parametrize(
    ("text", "unit", "more", "metric"),
    [
        ("sensor.scale_weight Weight", "kg", {"device_class": "weight", "value": 71}, "weight"),
        ("sensor.scale_weight Weight", "lb", {"device_class": "weight", "value": 160}, "weight"),
        ("sensor.kitchen_scale_weight", "g", {"device_class": "weight", "value": 350}, None),
        ("sensor.scale_muscle_mass", "kg", {}, "muscle_mass"),
        ("sensor.scale_fat_mass", "kg", {}, None),
        ("sensor.scale_fat_free_mass", "kg", {}, "lean_mass"),
        ("sensor.scale_weight_non_stabilized", "kg", {}, None),
        ("sensor.scale_real_time_weight", "kg", {}, None),
        ("sensor.scale_fat_ratio", "%", {}, "body_fat"),
        ("sensor.scale_visceral_fat", None, {"value": 5}, None),
        ("sensor.cuff_systolic", "mmHg", {"device_class": "pressure"}, "blood_pressure_systolic"),
        ("sensor.cuff_diastolic", "kPa", {}, "blood_pressure_diastolic"),
        ("sensor.cuff_pulse", "bpm", {}, "heart_rate"),
        ("sensor.watch_resting_heart_rate", "bpm", {}, "resting_heart_rate"),
        ("sensor.body_temperature", "°C", {"value": 36.6}, "body_temperature"),
        ("sensor.body_temperature", "°F", {"value": 98.2}, "body_temperature"),
        ("sensor.living_room_temperature", "°C", {"value": 21}, None),
        ("sensor.humidity", "%", {"device_class": "humidity"}, None),
        ("sensor.phone_battery", "%", {"device_class": "battery"}, None),
        ("sensor.watch_spo2", "%", {}, "oxygen_saturation"),
        ("sensor.house_energy", "kWh", {"state_class": "total_increasing"}, None),
        ("sensor.phone_steps", "steps", {"state_class": "total_increasing"}, "steps"),
        ("sensor.phone_step_goal", "steps", {}, None),
        ("sensor.pad_distance", "km", {"state_class": "total_increasing"}, "distance"),
        ("sensor.distance_to_work", "km", {"state_class": "measurement"}, None),
        ("sensor.pad_calories", "kcal", {}, "active_energy"),
        ("sensor.basal_metabolism", "kcal", {}, "resting_energy"),
        ("sensor.basal_metabolism", "kcal", {"state_class": "measurement"}, None),
        ("sensor.something", None, {}, None),
        ("sensor.water_meter", "L", {"state_class": "total_increasing"}, None),
        ("sensor.bottle_intake", "mL", {}, "hydration"),
    ],
)
def test_suggestion(text, unit, more, metric):
    assert suggest(Candidate(text=text, unit=unit, **more)) == metric


def test_electricity_fits_nothing():
    assert fitting("kWh") == []
