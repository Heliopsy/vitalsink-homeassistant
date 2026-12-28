"""Live data, from a change of a state to a message."""

import json
from datetime import timedelta
from pathlib import Path

import jsonschema
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import PAD, show_pad, values, workout

SCHEMA = json.loads((Path(__file__).parent / "generic-format.schema.json").read_text())
KG = {"unit_of_measurement": "kg"}


async def advance(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def walk(hass, freezer, seconds, start=0, step=10):
    # spec: values/Single measurements: Restart
    for done in range(step, seconds + 1, step):
        await advance(hass, freezer, step)
        show_pad(hass, "active", start + done)
        await hass.async_block_till_done()


async def test_weight(hass, make_entry, server, settle, freezer):
    hass.states.async_set("sensor.weight", "70", KG)
    entry = await make_entry(values({"sensor.weight": {"metric": "weight"}}))
    await advance(hass, freezer, 20)
    await settle()
    assert server.messages == []  # the old value is not new

    hass.states.async_set("sensor.weight", "71.0", KG)
    await advance(hass, freezer, 3)
    hass.states.async_set("sensor.weight", "71.4", KG)
    await hass.async_block_till_done()
    await advance(hass, freezer, 11)
    await settle()
    [reading] = server.readings
    assert (reading["value"], reading["unit"]) == (71.4, "kg")
    assert server.messages[0]["source"] == "Scale"
    jsonschema.validate(server.messages[0], SCHEMA)

    # spec: values/Counters are never counted twice: Reset
    hass.states.async_set("sensor.weight", "unavailable")
    await hass.config_entries.async_reload(entry.entry_id)
    await advance(hass, freezer, 60)
    hass.states.async_set("sensor.weight", "71.4", KG)
    await advance(hass, freezer, 60)
    await settle()
    assert len(server.readings) == 1


async def test_counter(hass, make_entry, server, settle, freezer):
    # spec: workouts/One workout per use: Pause
    freezer.move_to("2026-06-01T18:00:00Z")
    steps = {"unit_of_measurement": "steps"}
    hass.states.async_set("sensor.steps", "1000", steps)
    entry = await make_entry(values({"sensor.steps": {"metric": "steps", "daily": False}}))
    for value in (1200, 0, 50):
        await advance(hass, freezer, 90)
        hass.states.async_set("sensor.steps", str(value), steps)
        await hass.async_block_till_done()
    await advance(hass, freezer, 16 * 60)
    await settle()
    [reading] = server.readings
    assert reading["value"] == 250
    # Only the last total of the day counts, and a reload queues what is not sent yet.
    hass.states.async_set("sensor.steps", "80", steps)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await settle()
    assert server.readings[-1]["value"] == 280
    assert server.readings[-1]["id"] == reading["id"]


async def test_workout(hass, make_entry, server, settle, freezer):
    # spec: workouts/One workout per use: Accidental start
    show_pad(hass, "stopped", 0)
    await make_entry(workout())
    show_pad(hass, "active")
    await walk(hass, freezer, 300)
    assert hass.states.get("sensor.pad_workout").state == "running"
    show_pad(hass, "paused")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.pad_workout").state == "break"
    await advance(hass, freezer, 120)
    show_pad(hass, "active")
    await walk(hass, freezer, 300, start=300)
    show_pad(hass, "stopped")
    await advance(hass, freezer, 601)
    await settle()
    assert len(server.messages) == 1
    jsonschema.validate(server.messages[0], SCHEMA)
    [sent] = server.workouts
    assert sent["details"]["totals"] == {"distance_m": 600, "energy_kcal": 60}
    assert server.readings[0]["value"] == 1200
    assert hass.states.get("sensor.pad_workout").state == "idle"
    assert hass.states.get("event.pad_workout").attributes["event_type"] == "finished"


async def test_accidental_start(hass, make_entry, server, settle, freezer):
    # spec: workouts/One workout per use: Restart of Home Assistant
    show_pad(hass, "stopped", 0)
    await make_entry(workout())
    show_pad(hass, "active")
    await walk(hass, freezer, 60)
    show_pad(hass, "stopped")
    await advance(hass, freezer, 601)
    await settle()
    assert server.messages == []


async def test_restart_during_a_workout(hass, make_entry, server, settle, freezer):
    show_pad(hass, "stopped", 0)
    entry = await make_entry(workout())
    start = dt_util.utcnow()
    show_pad(hass, "active")
    await walk(hass, freezer, 300)
    assert await hass.config_entries.async_unload(entry.entry_id)
    show_pad(hass, "unavailable")
    await advance(hass, freezer, 240)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await advance(hass, freezer, 60)
    show_pad(hass, "active", 600)
    await walk(hass, freezer, 300, start=600)
    show_pad(hass, "stopped")
    await advance(hass, freezer, 601)
    await settle()
    [sent] = server.workouts
    assert dt_util.parse_datetime(sent["start"]) == start.replace(microsecond=0)
    assert sent["details"]["totals"]["distance_m"] == 900


async def one_workout(hass, freezer):
    show_pad(hass, "stopped", 0)
    show_pad(hass, "active")
    await walk(hass, freezer, 180)
    show_pad(hass, "stopped")
    await advance(hass, freezer, 601)
    await hass.async_block_till_done()


async def press(hass, entity):
    # spec: workouts/Ask who it was: Mine
    await hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)


async def test_this_was_me(hass, make_entry, server, settle, freezer):
    show_pad(hass, "stopped", 0)
    await make_entry(workout(shared=True, name="Pad Anna", key="a"))
    await make_entry(workout(shared=True, name="Pad Boris", key="b"), title="Boris")
    await one_workout(hass, freezer)
    await settle()
    assert server.messages == []
    assert hass.states.get("sensor.pad_anna_workouts_without_an_answer").state == "1"
    assert hass.states.get("sensor.pad_boris_workouts_without_an_answer").state == "1"
    await press(hass, "button.pad_anna_this_was_me")
    await settle()
    assert [m["source"] for m in server.messages] == ["Pad Anna"]
    assert hass.states.get("sensor.pad_boris_workouts_without_an_answer").state == "0"
    assert hass.states.get("event.pad_boris_workout").attributes["event_type"] == "dropped"


# spec: workouts/Ask who it was: Not mine or no answer
async def test_not_me_and_no_answer(hass, make_entry, server, settle, freezer):
    show_pad(hass, "stopped", 0)
    entry = await make_entry(workout(shared=True, expire_hours=1))
    await one_workout(hass, freezer)
    await press(hass, "button.pad_not_me")
    await one_workout(hass, freezer)
    # An answer is still possible after a restart.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.pad_workouts_without_an_answer").state == "1"
    await advance(hass, freezer, 3700)
    await settle()
    assert hass.states.get("sensor.pad_workouts_without_an_answer").state == "0"
    assert hass.states.get("event.pad_workout").attributes["event_type"] == "expired"
    assert server.messages == []


async def test_answer_from_an_automation(hass, make_entry, server, settle, freezer):
    show_pad(hass, "stopped", 0)
    await make_entry(workout(shared=True))
    await one_workout(hass, freezer)
    workout_id = hass.states.get("event.pad_workout").attributes["workout"]
    await hass.services.async_call(
        "vitalsink", "answer_workout", {"workout": workout_id, "mine": True}, blocking=True
    )
    await settle()
    assert len(server.workouts) == 1


async def test_renamed_and_deleted_entity(hass, make_entry, entity_registry):
    entity = entity_registry.async_get_or_create("sensor", "demo", "1", suggested_object_id="old")
    entry = await make_entry(values({entity.entity_id: {"metric": "weight"}}))
    entity_registry.async_update_entity(entity.entity_id, new_entity_id="sensor.new")
    await hass.async_block_till_done()
    assert list(entry.subentries["values1"].data["entities"]) == ["sensor.new"]
    entity_registry.async_remove("sensor.new")
    await hass.async_block_till_done()
    issue = ir.async_get(hass).async_get_issue("vitalsink", f"entity_gone_{entry.entry_id}")
    assert issue.translation_placeholders["entities"] == "sensor.new"
    assert PAD
