"""Older data, from a real recorder in memory."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from .conftest import show_pad, values, workout

KG = {"unit_of_measurement": "kg"}
STEPS = {"unit_of_measurement": "steps"}


@pytest.fixture
async def past(recorder_mock, hass, freezer):
    """Two days with a weight, steps and a walk each. Then the integration is added."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-06-01T06:00:00Z")

    async def at(seconds):
        freezer.tick(timedelta(seconds=seconds))
        await hass.async_block_till_done()

    hass.states.async_set("sensor.weight", "70", KG)
    hass.states.async_set("sensor.steps", "100", STEPS)
    show_pad(hass, "stopped", 0)
    for day in range(2):
        await at(3600)
        hass.states.async_set("sensor.weight", "unavailable")
        await at(60)
        hass.states.async_set("sensor.weight", str(71 + day), KG)
        hass.states.async_set("sensor.steps", str(1100 + 1000 * day), STEPS)
        await at(60)
        show_pad(hass, "active", 0)
        for minute in range(1, 11):
            await at(60)
            show_pad(hass, "active", minute * 60)
        await at(1)
        show_pad(hass, "stopped")
        await at(23 * 3600)
    await async_wait_recording_done(hass)


async def send(hass, entry, **more):
    return await hass.services.async_call(
        "vitalsink",
        "send_history",
        {"config_entry_id": entry.entry_id, "since": "2026-06-01", **more},
        blocking=True,
        return_response=True,
    )


SCALE = {
    "sensor.weight": {"metric": "weight"},
    "sensor.steps": {"metric": "steps", "daily": False},
}


# spec: history/Send older data: Preview
# spec: history/Send older data: Repeat
async def test_preview_send_and_repeat(hass, past, make_entry, server, settle):
    entry = await make_entry(values(SCALE), workout())
    preview = await send(hass, entry)
    assert (preview["values"], preview["daily_totals"], len(preview["workouts"])) == (3, 2, 2)
    assert preview["workouts"][0] == {
        "source": "Pad", "start": "2026-06-01T09:02:00+02:00", "minutes": 10,
    }  # fmt: skip
    assert preview["queued"] is False
    await settle()
    assert server.messages == []

    result = await send(hass, entry, preview=False)
    assert result["queued"] is True
    await settle()
    first = {r["id"]: r["value"] for r in server.readings}
    assert first["steps@day-2026-06-01"] == 1000
    assert first["steps@day-2026-06-02"] == 1000
    assert [w["details"]["totals"]["distance_m"] for w in server.workouts] == [600, 600]

    server.messages.clear()
    again = await send(hass, entry, preview=False)
    assert (again["workouts"], again["workouts_already_sent"]) == ([], 2)
    await send(hass, entry, preview=False, again=True)
    await settle()
    assert {r["id"]: r["value"] for r in server.readings} == first
    assert len({w["id"] for w in server.workouts}) == 2


# spec: history/Send older data: Repeat
async def test_live_and_history_agree(hass, recorder_mock, make_entry, server, settle, freezer):
    from .test_live import advance, one_workout

    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-06-01T06:00:00Z")
    hass.states.async_set("sensor.weight", "70", KG)
    hass.states.async_set("sensor.steps", "100", STEPS)
    show_pad(hass, "stopped", 0)
    entry = await make_entry(values(SCALE), workout())
    await advance(hass, freezer, 60)
    hass.states.async_set("sensor.weight", "71", KG)
    hass.states.async_set("sensor.steps", "400", STEPS)
    await one_workout(hass, freezer)
    await advance(hass, freezer, 1000)
    await settle()
    live_readings = {r["id"]: r for r in server.readings}
    [live_workout] = server.workouts
    server.messages.clear()
    await async_wait_recording_done(hass)
    await send(hass, entry, preview=False, again=True)
    await settle()
    past_readings = {r["id"]: r for r in server.readings}
    assert live_readings.items() <= past_readings.items()
    assert server.workouts == [live_workout]


# spec: history/Send older data: Shared machine
# spec: workouts/Ask who it was: Not mine or no answer
async def test_shared_machine(hass, past, make_entry, server, settle):
    entry = await make_entry(workout(shared=True))
    preview = await send(hass, entry)
    assert (preview["workouts"], preview["workouts_of_shared_machines_left_out"]) == ([], 2)
    source = entry.runtime_data.sources["workout1"]
    first = dt_util.parse_datetime("2026-06-01T09:02:00+02:00").timestamp()
    source.ledger.note("workout@x", first, first + 600, "dropped")
    preview = await send(hass, entry, all_mine=True)
    assert len(preview["workouts"]) == 1
    assert preview["workouts_of_shared_machines_left_out"] == 1


async def test_by_clicking(hass, past, make_entry, server, settle):
    entry = await make_entry(values(SCALE), workout())
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"since": "2027-01-01", "again": False}
    )
    assert result["errors"] == {"base": "future"}
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"since": "2026-06-02", "again": False}
    )
    assert result["step_id"] == "preview"
    assert result["description_placeholders"]["workouts"] == "1"
    assert result["description_placeholders"]["list"] == "- 2026-06-02 09:14, 10 min, Pad"
    result = await hass.config_entries.options.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "history_queued"
    await settle()
    assert len(server.workouts) == 1


async def test_nothing_to_find_and_too_much(hass, past, make_entry):
    entry = await make_entry(values({"sensor.other": {"metric": "weight"}}))
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"since": "2026-06-01", "again": False}
    )
    assert result["reason"] == "nothing_found"
    entry = await make_entry(values(SCALE, key="v2"))
    with patch("custom_components.vitalsink.runtime.MAX_ITEMS", 1):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"since": "2026-06-01", "again": False}
        )
        result = await hass.config_entries.options.async_configure(flow["flow_id"], {})
    assert result["errors"] == {"base": "too_much"}
    assert get_instance(hass)


async def test_without_a_recorder(hass, make_entry):
    entry = await make_entry(values(SCALE))
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"since": "2026-06-01", "again": False}
    )
    assert result["errors"] == {"base": "no_recorder"}


async def test_bad_connection_and_resets(hass, recorder_mock, make_entry, server, settle, freezer):
    """A pad that drops its connection all the time, for days, with the counters starting again."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-06-01T06:00:00Z")

    async def at(seconds):
        freezer.tick(timedelta(seconds=seconds))
        await hass.async_block_till_done()

    for _ in range(3):
        for _ in range(20):  # nobody walks, but it comes and goes
            show_pad(hass, "stopped", 0)
            await at(300)
            show_pad(hass, "unavailable")
            await at(300)
        show_pad(hass, "active", 0)
        for done in range(30, 1201, 30):
            await at(30)
            if done % 300 == 150:
                show_pad(hass, "unavailable")
                await at(20)
                show_pad(hass, "stopped", 0)  # what it says before the first real answer
                await at(1)
            show_pad(hass, "active", done)
        await at(5)
        show_pad(hass, "unavailable")
        await at(20 * 3600)
    await async_wait_recording_done(hass)
    entry = await make_entry(workout(shared=True))
    preview = await send(hass, entry, all_mine=True)
    assert len(preview["workouts"]) == 3
    await send(hass, entry, preview=False, all_mine=True)
    await settle()
    totals = [w["details"]["totals"] for w in server.workouts]
    assert totals == [{"distance_m": 1200, "energy_kcal": 120}] * 3
    assert [r["value"] for r in server.readings] == [2400] * 3
