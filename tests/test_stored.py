"""Data that an installed version has on disk must stay readable. Never edit the fixtures."""

import json
from pathlib import Path
from types import MappingProxyType

import pytest
from homeassistant.config_entries import ConfigSubentry
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import KG, show_pad
from .test_live import advance, walk

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("stored-*.json"))


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
async def test_stored_data(hass, server, settle, freezer, hass_storage, path):
    """An update in the middle of a walk, with a sent, a waiting and a queued workout."""
    old = json.loads(path.read_text())
    freezer.move_to(old["time"])
    entry = MockConfigEntry(
        domain="vitalsink", entry_id="entry", version=old["version"], data=old["entry"]
    )
    entry.add_to_hass(hass)
    for key, kind, data in old["subentries"]:
        subentry = ConfigSubentry(
            data=MappingProxyType(data),
            subentry_type=kind,
            title=data["name"],
            unique_id=None,
            subentry_id=key,
        )
        hass.config_entries.async_add_subentry(entry, subentry)
    hass_storage["vitalsink.entry"] = old["storage"]
    show_pad(hass, "active", 60)
    hass.states.async_set("sensor.steps", "600", {"unit_of_measurement": "steps"})
    hass.states.async_set("sensor.weight", "71", KG)
    assert await hass.config_entries.async_setup("entry")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.pad_workout").state == "running"
    waiting = hass.states.get("sensor.shared_pad_workouts_without_an_answer")
    assert waiting.state == "1"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.shared_pad_this_was_me"}, blocking=True
    )
    await walk(hass, freezer, 240, start=60)
    show_pad(hass, "stopped")
    await advance(hass, freezer, 1000)
    await settle()
    sent = {(m["source"], w["id"]): w for m in server.messages for w in m.get("workouts", [])}
    assert {key: w["details"]["totals"]["distance_m"] for key, w in sent.items()} == {
        ("Pad", "workout@2026-06-01T08:00:00Z"): 180,
        ("Shared pad", "workout@2026-06-01T08:00:00Z"): 180,
        ("Pad", "workout@2026-06-01T09:00:00Z"): 300,
    }
    ids = {r["id"]: r["value"] for r in server.readings}
    assert ids["steps@day-2026-06-01"] == 500
    assert ids["weight@2026-06-01T07:00:00Z"] == 71
    assert ids["steps@workout@2026-06-01T09:00:00Z"] == 600
    assert dt_util.utcnow().isoformat() > old["time"]
