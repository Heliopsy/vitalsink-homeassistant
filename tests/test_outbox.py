import json

import aiohttp
import pytest
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.vitalsink import outbox as module
from custom_components.vitalsink.model import Item
from custom_components.vitalsink.outbox import Outbox, blamed, encode

from .conftest import values


def reading(n: int, source="Scale", metric="weight", value=71.0) -> Item:
    item_id = f"{metric}@{n}"
    return Item(
        source,
        item_id,
        (
            {
                "id": item_id,
                "metric": metric,
                "value": value,
                "unit": "kg",
                "start": "2026-06-01T08:00:00+02:00",
            },
        ),
    )


WEIGHT = {"sensor.weight": {"metric": "weight"}}


def test_newer_version_replaces_the_waiting_one():
    box = Outbox()
    box.add([reading(1), reading(2), reading(1, value=72)])
    assert [i.readings[0]["value"] for i in box] == [72, 71]
    sent = list(box)
    box.add([reading(2, value=73)])
    box.remove(sent)
    assert [i.readings[0]["value"] for i in box] == [73]
    again = Outbox(json.loads(json.dumps(box.as_dict())))
    assert list(again) == list(box)


def test_queue_full(monkeypatch):
    monkeypatch.setattr(module, "MAX_ITEMS", 3)
    box = Outbox()
    assert box.add(reading(n) for n in range(5)) == 2
    assert [i.id for i in box] == ["weight@2", "weight@3", "weight@4"]
    assert box.dropped == 2


def test_one_source_per_message_and_limits():
    box = Outbox()
    box.add([reading(1), reading(2, source="Watch"), reading(3)])
    assert [i.id for i in box.next_items(500)] == ["weight@1", "weight@3"]
    count, _ = encode([reading(n) for n in range(100)], 2000)
    assert 5 < count < 20
    assert encode([reading(1)], 10)[0] == 1


def test_who_is_to_blame():
    pair = Item("Cuff", "bp", ({"metric": "a"}, {"metric": "b"}))
    walk = Item("Cuff", "w", workout={"id": "w"})
    items = [pair, walk, reading(1)]
    assert blamed(items, "readings[1].value") is pair
    assert blamed(items, "readings[2].value") is items[2]
    assert blamed(items, "workouts[0].start") is walk
    assert blamed(items, "readings[9]") is None
    assert blamed(items, "source") is None


# spec: delivery/Within the limits of the server: Large queue
async def test_large_queue(hass, make_entry, server, settle):
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add(reading(n) for n in range(1200))
    await settle()
    assert [len(m["readings"]) for m in server.messages] == [500, 500, 200]
    assert server.readings[0]["id"] == "weight@0"
    assert hass.states.get("sensor.anna_waiting").state == "0"
    assert hass.states.get("sensor.anna_last_sent").state != "unknown"


# spec: delivery/Nothing is lost while the server is away: Server away, then a restart
# spec: delivery/Show how it is going: Server away
async def test_server_away_and_restart(hass, make_entry, server, settle):
    # spec: connection/Ask again when the token is refused: Device revoked
    server.error = aiohttp.ClientConnectionError("https://vitalsink.example is away")
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add([reading(1), reading(2)])
    await settle()
    assert hass.states.get("sensor.anna_last_problem").state == "unreachable"
    assert hass.states.get("sensor.anna_waiting").state == "2"
    assert await hass.config_entries.async_unload(entry.entry_id)
    server.error = None
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle()
    assert [r["id"] for r in server.readings] == ["weight@1", "weight@2"]
    assert hass.states.get("sensor.anna_last_problem").state == "none"


async def test_token_refused(hass, make_entry, server, settle):
    # spec: delivery/Refused items are shown: One bad item
    server.answers = [(401, {})]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add([reading(1)])
    await settle()
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"
    assert hass.states.get("sensor.anna_last_problem").state == "code_needed"
    server.mock.post(
        "https://vitalsink.example/v1/generic/pair", json={"token": "new", "max_bytes": 1000}
    )
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "abc"})
    assert result["reason"] == "reauth_successful"
    await settle()
    assert entry.data["token"] == "new"
    assert len(server.readings) == 1


async def test_one_bad_item(hass, make_entry, server, settle, hass_client):
    server.answers = [(422, {"error": "must not be below 0", "position": "readings[1].value"})]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add(reading(n) for n in range(3))
    await settle()
    assert [r["id"] for r in server.readings] == ["weight@0", "weight@2"]
    assert hass.states.get("sensor.anna_refused").state == "1"
    issue = ir.async_get(hass).async_get_issue("vitalsink", f"refused_{entry.entry_id}")
    assert issue.translation_placeholders["reasons"] == "value must not be below 0"
    entry.runtime_data.settle_issue("refused", again=True)
    await settle()
    assert server.readings[-1]["id"] == "weight@1"
    assert not ir.async_get(hass).async_get_issue("vitalsink", f"refused_{entry.entry_id}")


async def test_bad_item_without_a_position(hass, make_entry, server, settle):
    bad = (422, {"error": "the message cannot be read"})
    server.answers = [bad, bad, bad]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add(reading(n) for n in range(4))
    await settle()
    assert len(entry.runtime_data.outbox.refused) == 1
    assert len(server.readings) == 3


async def test_too_large(hass, make_entry, server, settle):
    server.answers = [(413, {"error": "too large"})]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add(reading(n) for n in range(4))
    await settle()
    assert [len(m["readings"]) for m in server.messages] == [2, 2]


async def test_format_off_and_values_left_out(hass, make_entry, server, settle):
    server.answers = [(404, {}), (503, {}), (302, {}), (200, {"rejected": 2, "unknown": None})]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add([reading(1)])
    for _ in range(4):
        entry.runtime_data.sender.hurry()
        await settle()
    assert len(server.readings) == 1
    issues = ir.async_get(hass)
    assert not issues.async_get_issue("vitalsink", f"format_off_{entry.entry_id}")
    issue = issues.async_get_issue("vitalsink", f"left_out_{entry.entry_id}")
    assert issue.translation_placeholders["count"] == "2"


async def fix(hass, client, issue_id, *answers):
    """Go through a repair like a person."""
    path = "/api/repairs/issues/fix"
    body = {"handler": "vitalsink", "issue_id": issue_id}
    result = await (await client.post(path, json=body)).json()
    for answer in answers:
        result = await (await client.post(f"{path}/{result['flow_id']}", json=answer)).json()
    await hass.async_block_till_done()
    return result


# spec: delivery/Nothing is lost while the server is away: Queue full
async def test_queue_full_is_shown(hass, make_entry, server, settle, hass_client, monkeypatch):
    monkeypatch.setattr(module, "MAX_ITEMS", 3)
    await async_setup_component(hass, "repairs", {})
    server.error = aiohttp.ClientConnectionError()
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add(reading(n) for n in range(5))
    await settle()
    assert [i.id for i in entry.runtime_data.outbox] == ["weight@2", "weight@3", "weight@4"]
    issue_id = f"dropped_{entry.entry_id}"
    issue = ir.async_get(hass).async_get_issue("vitalsink", issue_id)
    assert issue.translation_placeholders["count"] == "2"
    result = await fix(hass, await hass_client(), issue_id, {})
    assert result["type"] == "create_entry"
    assert not ir.async_get(hass).async_get_issue("vitalsink", issue_id)


# spec: delivery/Refused items are shown: One bad item
@pytest.mark.parametrize(("choice", "sent"), [("again", 1), ("discard", 0)])
async def test_repair(hass, make_entry, server, settle, hass_client, choice, sent):
    await async_setup_component(hass, "repairs", {})
    server.answers = [(422, {"error": "is wrong", "position": "readings[0].value"})]
    entry = await make_entry(values(WEIGHT))
    entry.runtime_data.add([reading(1)])
    await settle()
    issue_id = f"refused_{entry.entry_id}"
    result = await fix(hass, await hass_client(), issue_id)
    assert result["menu_options"] == ["again", "discard"]
    assert result["description_placeholders"]["count"] == "1"
    await fix(hass, await hass_client(), issue_id, {"next_step_id": choice})
    await settle()
    assert len(server.readings) == sent
    assert entry.runtime_data.outbox.refused == []
    assert not ir.async_get(hass).async_get_issue("vitalsink", issue_id)
