"""No health data, token or address in diagnostics, logs and files that others see."""

import json
import logging
import re
from pathlib import Path

import aiohttp
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.vitalsink import presets
from custom_components.vitalsink.metrics import METRICS
from custom_components.vitalsink.sessions import Role

from .conftest import TOKEN, show_pad, values, workout
from .test_live import one_workout

ROOT = Path(presets.__file__).parent
SECRETS = [TOKEN, "vitalsink.example", "71.37", "sensor.", "Secret name", "Anna", "Pad"]


# spec: connection/Private diagnostics and logs: Download diagnostics
async def test_diagnostics_and_logs(hass, make_entry, server, settle, freezer, hass_client, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.vitalsink")
    server.error = aiohttp.ClientConnectionError("https://vitalsink.example refused")
    show_pad(hass, "stopped", 0)
    scale = values({"sensor.weight": {"metric": "weight"}}, name="Secret name")
    entry = await make_entry(scale, workout(shared=True))
    hass.states.async_set("sensor.weight", "71.37", {"unit_of_measurement": "kg"})
    await one_workout(hass, freezer)
    await settle()
    found = json.dumps(await get_diagnostics_for_config_entry(hass, hass_client, entry))
    data = json.loads(found)
    data = data.get("data", data)
    assert data["waiting"] == {"weight": 1}
    assert data["problem"] == "unreachable"
    own_logs = [r.getMessage() for r in caplog.records if "vitalsink" in r.name]
    assert own_logs == ["Sending to vitalsink: unreachable, 1 waiting"]
    for secret in SECRETS:
        assert secret not in json.dumps(data), secret
        assert not [line for line in own_logs if secret in line]


async def test_removed_entry_leaves_nothing(hass, make_entry, hass_storage):
    entry = await make_entry(values({"sensor.weight": {"metric": "weight"}}))
    entry.runtime_data.save(at_once=True)
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(entry.entry_id)
    assert f"vitalsink.{entry.entry_id}" not in hass_storage


def test_presets_are_complete():
    found = {preset.id: preset for preset in presets.load()}
    assert set(found) >= {"king_smith", "ftms", "withings"}
    for path in (ROOT / "presets").glob("*.json"):
        data = json.loads(path.read_text())
        assert path.stem == data["id"]
        assert data["source"].startswith("https://")
        assert data["read_version"]
        assert data["kind"] in ("workout", "values")
        assert set(data.get("roles", {})) <= set(Role)
        assert set(data.get("metrics", {}).values()) <= {*METRICS, None}


def _texts(node, path=""):
    if isinstance(node, dict):
        return {k: v for key, sub in node.items() for k, v in _texts(sub, f"{path}/{key}").items()}
    return {path: node}


def test_both_languages_have_the_same_texts():
    en, bg = (
        _texts(json.loads((ROOT / "translations" / f"{code}.json").read_text()))
        for code in ("en", "bg")
    )
    assert en.keys() == bg.keys()
    for key, text in en.items():
        assert sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", bg[key])), key
        assert "\u2014" not in text + bg[key]
        if not key.endswith(("/vo2_max", "/body_battery")):
            assert text != bg[key], key
