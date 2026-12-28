"""Every form, as a person would fill it in."""

import aiohttp
import probatio
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vitalsink.client import clean_address
from custom_components.vitalsink.const import DOMAIN

from .conftest import ADDRESS, PAD, show_pad, values, workout

PAIR = f"{ADDRESS}/v1/generic/pair"
INPUT = {"name": "Anna", "url": f"{ADDRESS}/devices/connect/script", "code": " abcde-fghjk-lmnpq "}


async def start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


# spec: connection/Pair with a code: Right code
async def test_pair(hass, aioclient_mock):
    aioclient_mock.post(PAIR, json={"token": "secret-token", "max_bytes": 4_194_304})
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Anna"
    assert result["data"] == {
        "url": ADDRESS,
        "token": "secret-token",
        "max_bytes": 4_194_304,
    }
    assert aioclient_mock.mock_calls[0][2] == {"code": "ABCDE-FGHJK-LMNPQ"}


# spec: connection/Pair with a code: Something is wrong
# spec: connection/Only the configured address: Redirect
@pytest.mark.parametrize(
    ("answer", "errors"),
    [
        ({"status": 401}, {"code": "wrong_code"}),
        ({"status": 422}, {"code": "wrong_code"}),
        ({"status": 404}, {"base": "format_off"}),
        ({"status": 200, "text": "<html>"}, {"base": "format_off"}),
        ({"status": 503}, {"base": "unexpected_answer"}),
        ({"status": 302, "headers": {"Location": "https://other.example"}},
         {"base": "unexpected_answer"}),
        ({"exc": TimeoutError}, {"base": "unreachable"}),
        ({"exc": aiohttp.ClientConnectionError}, {"base": "unreachable"}),
        ({"exc": aiohttp.ClientConnectorCertificateError(None, ValueError())},
         {"base": "certificate"}),
    ],
)  # fmt: skip
async def test_pairing_goes_wrong_and_then_right(hass, aioclient_mock, answer, errors):
    aioclient_mock.post(PAIR, **answer)
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], INPUT)
    assert result["errors"] == errors
    assert len(aioclient_mock.mock_calls) == 1  # no redirect was followed
    aioclient_mock.clear_requests()
    aioclient_mock.post(PAIR, json={"token": "t", "max_bytes": 1000})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


# spec: connection/Encrypted connection only: Plain http in the network
@pytest.mark.parametrize(
    ("url", "error"),
    [
        ("http://vitalsink.example", "not_encrypted"),
        ("http://192.0.2.10:8080", "not_encrypted"),
        ("http://localhost.example", "not_encrypted"),
        ("ftp://vitalsink.example", "invalid_address"),
        ("https://", "invalid_address"),
        ("https://a:99999", "invalid_address"),
    ],
)
async def test_address_refused(hass, aioclient_mock, url, error):
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {**INPUT, "url": url})
    assert result["errors"] == {"url": error}
    assert aioclient_mock.mock_calls == []


@pytest.mark.parametrize(
    ("text", "address"),
    [
        ("vitalsink.example", "https://vitalsink.example"),
        ("https://user:pass@vitalsink.example:8443/a?b#c", "https://vitalsink.example:8443"),
        ("http://localhost:8080/", "http://localhost:8080"),
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080"),
        ("http://[::1]:8080", "http://[::1]:8080"),
    ],
)
def test_clean_address(text, address):
    assert clean_address(text) == address


async def test_new_address(hass, make_entry, aioclient_mock):
    entry = await make_entry()
    aioclient_mock.post("https://new.example/v1/generic/pair", json={"token": "n", "max_bytes": 9})
    flow = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": "https://new.example", "code": "abc"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert dict(entry.data) == {"url": "https://new.example", "token": "n", "max_bytes": 9}


async def add(hass, entry, kind):
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, kind), context={"source": config_entries.SOURCE_USER}
    )


async def go(hass, result, user_input):
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], user_input)
    await hass.async_block_till_done()  # a new source reloads the entry
    return result


def offered(result, field="entities"):
    return result["data_schema"].schema[field].config["include_entities"]


def suggested(result, field):
    for key in result["data_schema"].schema:
        if key == field:
            if isinstance(key, probatio.Required) and callable(key.default):
                return key.default()
            return (key.description or {}).get("suggested_value")
    raise KeyError(field)


@pytest.fixture
def home(hass):
    for entity, value, unit, more in [
        ("sensor.scale_weight", "71.4", "kg", {"device_class": "weight"}),
        ("sensor.watch_pulse", "62", "bpm", {}),
        ("sensor.phone_daily_steps", "4000", "steps", {"state_class": "total_increasing"}),
        ("sensor.living_room_temperature", "21", "°C", {"device_class": "temperature"}),
        ("sensor.house_energy", "812", "kWh", {"device_class": "energy"}),
        ("sensor.odd_name", "70", "kg", {}),
        ("sensor.some_text", "hello", None, {}),
    ]:
        attributes = {"friendly_name": entity.partition(".")[2].replace("_", " ").title(), **more}
        if unit:
            attributes["unit_of_measurement"] = unit
        hass.states.async_set(entity, value, attributes)


# spec: connection/Pair with a code: What comes next
@pytest.mark.parametrize(
    ("fixtures", "step"),
    [(["home"], "user"), (["home", "pad_device"], "user"), ([], "device")],
)
async def test_what_comes_next(hass, aioclient_mock, request, fixtures, step):
    for name in fixtures:
        request.getfixturevalue(name)
    aioclient_mock.post(PAIR, json={"token": "t", "max_bytes": 1000})
    result = await hass.config_entries.flow.async_configure((await start(hass))["flow_id"], INPUT)
    kind, flow_id = result["next_flow"]
    assert kind == "config_subentries_flow"
    flow = hass.config_entries.subentries.async_get(flow_id)
    assert flow["step_id"] == step
    assert flow["handler"][1] == ("values" if fixtures == ["home"] else "workout")


# spec: values/Suggest what fits: Scale and room thermometer
# spec: values/Suggest what fits: Not in the list
async def test_values(hass, make_entry, home):
    entry = await make_entry()
    result = await add(hass, entry, "values")
    assert offered(result) == [
        "sensor.phone_daily_steps",
        "sensor.scale_weight",
        "sensor.watch_pulse",
    ]
    result = await go(hass, result, {"name": "Things", "show_all": True})
    assert "sensor.living_room_temperature" in offered(result)
    assert "sensor.odd_name" in offered(result)
    assert "sensor.house_energy" not in offered(result)
    assert "sensor.some_text" not in offered(result)

    chosen = ["sensor.scale_weight", "sensor.watch_pulse", "sensor.phone_daily_steps"]
    result = await go(hass, result, {"name": "Things"})
    assert result["errors"] == {"entities": "nothing_chosen"}
    result = await go(hass, result, {"name": "a/b", "entities": chosen})
    assert result["errors"] == {"name": "invalid_name"}
    result = await go(hass, result, {"name": "Things", "entities": chosen})
    assert result["step_id"] == "metrics"
    weight = "Scale Weight (sensor.scale_weight)"
    pulse = "Watch Pulse (sensor.watch_pulse)"
    steps = "Phone Daily Steps (sensor.phone_daily_steps)"
    assert suggested(result, weight) == "weight"
    assert suggested(result, pulse) == "heart_rate"
    assert result["data_schema"].schema[pulse].config["options"] == [
        "heart_rate",
        "resting_heart_rate",
    ]
    result = await go(hass, result, {weight: "weight", pulse: "resting_heart_rate", steps: "steps"})
    assert result["step_id"] == "details"
    result = await go(hass, result, {steps: "daily"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    [subentry] = entry.subentries.values()
    assert subentry.title == "Things"
    assert dict(subentry.data) == {
        "name": "Things",
        "entities": {
            "sensor.scale_weight": {"metric": "weight"},
            "sensor.watch_pulse": {"metric": "resting_heart_rate"},
            "sensor.phone_daily_steps": {"metric": "steps", "daily": True},
        },
    }
    result = await add(hass, entry, "values")
    result = await go(hass, result, {"name": "Things", "entities": chosen})
    assert result["errors"] == {"name": "name_used"}


async def test_same_metric_twice(hass, make_entry, home):
    entry = await make_entry()
    result = await add(hass, entry, "values")
    result = await go(hass, result, {"name": "Things", "show_all": True})
    result = await go(
        hass, result, {"name": "Things", "entities": ["sensor.scale_weight", "sensor.odd_name"]}
    )
    both = {
        "Scale Weight (sensor.scale_weight)": "weight",
        "Odd Name (sensor.odd_name)": "weight",
    }
    # Nothing suggests what "odd name" is, so somebody has to say it.
    odd = "Odd Name (sensor.odd_name)"
    result = await go(hass, result, {k: v for k, v in both.items() if k != odd})
    assert result["errors"] == {odd: "choose"}
    result = await go(hass, result, both)
    assert result["errors"] == {"base": "metric_twice"}


# spec: values/Suggest what fits: Sensors of a machine
@pytest.mark.parametrize("known", [True, False])
async def test_machine_is_no_single_value(hass, make_entry, home, request, known):
    if known:
        request.getfixturevalue("pad_device")
        entry = await make_entry()
    else:
        show_pad(hass, "stopped", 0)
        entry = await make_entry(workout())
    result = await add(hass, entry, "values")
    assert not [entity for entity in offered(result) if "pad" in entity]
    result = await go(hass, result, {"name": "Things", "show_all": True})
    assert PAD["steps"] in offered(result)


async def test_nothing_fits(hass, make_entry):
    entry = await make_entry()
    result = await add(hass, entry, "values")
    assert result["reason"] == "nothing_fits"


async def test_change_values(hass, make_entry, home):
    entry = await make_entry(values({"sensor.watch_pulse": {"metric": "heart_rate"}}, name="Watch"))
    result = await entry.start_subentry_reconfigure_flow(hass, "values1")
    assert suggested(result, "entities") == ["sensor.watch_pulse"]
    result = await go(hass, result, {"name": "Watch", "entities": ["sensor.watch_pulse"]})
    result = await go(hass, result, {"Watch Pulse (sensor.watch_pulse)": "heart_rate"})
    result = await go(hass, result, {"period": "300"})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries["values1"].data["period"] == 300
    assert entry.state is config_entries.ConfigEntryState.LOADED


KEYS = {
    "state": "walkingpad_state",
    "speed": "walkingpad_current_speed",
    "duration": "walkingpad_duration",
    "distance": "walkingpad_distance",
    "steps": "walkingpad_steps",
    "calories": "walkingpad_calories",
}


@pytest.fixture
def pad_device(hass, entity_registry):
    pad = MockConfigEntry(domain="king_smith")
    pad.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=pad.entry_id, identifiers={("king_smith", "pad")}, name="WalkingPad"
    )
    for role, key in {**KEYS, "": "walkingpad_max_speed"}.items():
        entity_registry.async_get_or_create(
            "sensor",
            "king_smith",
            f"00:00-{key}",
            config_entry=pad,
            device_id=device.id,
            translation_key=key,
            suggested_object_id=f"pad_{role or 'max_speed'}",
        )
    show_pad(hass, "stopped", 0)
    hass.states.async_set("sensor.pad_max_speed", "6", {"unit_of_measurement": "km/h"})
    return device


MORE = {"min_minutes": 2, "break_minutes": 10, "expire_hours": 48, "per_workout": True}


# spec: workouts/Presets are data: Walking pad
# spec: workouts/Ask who it was: Setup
async def test_walking_pad(hass, make_entry, pad_device):
    entry = await make_entry()
    result = await add(hass, entry, "workout")
    options = result["data_schema"].schema["machine"].config["options"]
    assert options[0] == {
        "value": pad_device.id,
        "label": "WalkingPad (KingSmith WalkingPad)",
    }
    result = await go(hass, result, {"machine": pad_device.id})
    assert result["step_id"] == "entities"
    assert {role: suggested(result, role) for role in KEYS} == PAD
    assert suggested(result, "activity") == "walking"
    result = await go(hass, result, {"name": "WalkingPad", "activity": "walking", **PAD})
    assert result["step_id"] == "states"
    assert suggested(result, "active_states") == ["active", "starting"]
    states = {"active_states": ["active", "starting"], "paused_states": ["active"]}
    result = await go(hass, result, states)
    assert result["errors"] == {"base": "state_twice"}
    result = await go(hass, result, {**states, "paused_states": ["paused"]})
    assert result["step_id"] == "people"
    [shared] = [key for key in result["data_schema"].schema if key == "shared"]
    assert isinstance(shared, probatio.Optional)  # the frontend would fill in a required one
    result = await go(hass, result, {"send_steps": True, "more": MORE})
    assert result["errors"] == {"shared": "choose"}
    result = await go(hass, result, {"shared": "yes", "send_steps": True, "more": MORE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    [subentry] = entry.subentries.values()
    assert dict(subentry.data) == {
        "name": "WalkingPad",
        "activity": "walking",
        "roles": PAD,
        "active_states": ["active", "starting"],
        "paused_states": ["paused"],
        "per_workout": True,
        "shared": True,
        "send_steps": True,
        "min_minutes": 2,
        "break_minutes": 10,
        "expire_hours": 48,
    }


async def test_other_machine(hass, make_entry, pad_device, entity_registry):
    entry = await make_entry()
    result = await add(hass, entry, "workout")
    result = await go(hass, result, {"machine": "other"})
    result = await go(hass, result, {"device": pad_device.id})
    assert {role: suggested(result, role) for role in KEYS} == PAD
    result = await go(hass, result, {"name": "Bike"})
    assert result["errors"] == {"activity": "choose"}
    result = await go(hass, result, {"name": "Bike", "activity": "biking_stationary"})
    assert result["errors"] == {"base": "nothing_tells"}
    result = await go(
        hass, result, {"name": "Bike", "activity": "biking_stationary", "speed": PAD["speed"]}
    )
    assert result["step_id"] == "people"  # no words to ask about
    result = await go(hass, result, {"shared": "no", "more": MORE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    [subentry] = entry.subentries.values()
    assert subentry.data["send_steps"] is False


async def test_change_machine(hass, make_entry):
    show_pad(hass, "stopped", 0)
    entry = await make_entry(workout(shared=True))
    result = await entry.start_subentry_reconfigure_flow(hass, "workout1")
    assert suggested(result, "state") == PAD["state"]
    result = await go(hass, result, {"name": "Pad", "activity": "walking", **PAD})
    result = await go(hass, result, {"active_states": ["active"], "paused_states": ["paused"]})
    [shared] = [key for key in result["data_schema"].schema if key == "shared"]
    assert shared.default() == "yes"
    more = {**MORE, "break_minutes": 5}
    result = await go(hass, result, {"shared": "no", "send_steps": False, "more": more})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    data = entry.subentries["workout1"].data
    assert (data["shared"], data["send_steps"], data["break_minutes"]) == (False, False, 5)
