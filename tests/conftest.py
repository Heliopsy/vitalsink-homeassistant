import asyncio
import gzip
import json
import time
from types import MappingProxyType
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigSubentry
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vitalsink import outbox
from custom_components.vitalsink.const import DOMAIN

ADDRESS = "https://vitalsink.example"
TOKEN = "secret-token"
PAD = {
    "state": "sensor.pad_state",
    "speed": "sensor.pad_speed",
    "duration": "sensor.pad_duration",
    "distance": "sensor.pad_distance",
    "steps": "sensor.pad_steps",
    "calories": "sensor.pad_calories",
}
KG = {"unit_of_measurement": "kg"}
UNITS = {"speed": "km/h", "duration": "s", "distance": "km", "steps": "steps", "calories": "kcal"}


class Server:
    """Answers like vitalsink and remembers what it got."""

    def __init__(self, aioclient_mock):
        self.mock = aioclient_mock
        self.messages: list[dict[str, Any]] = []
        self.answers: list[tuple[int, dict[str, Any]]] = []
        self.error: Exception | None = None
        aioclient_mock.post(f"{ADDRESS}/v1/generic/upload", side_effect=self._upload)

    async def _upload(self, method, url, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import (
            AiohttpClientMockResponse,
        )

        if self.error:
            raise self.error
        message = json.loads(gzip.decompress(data))
        status, answer = self.answers.pop(0) if self.answers else (200, {"status": "stored"})
        if status == 200:
            self.messages.append(message)
        return AiohttpClientMockResponse(method, url, status=status, json=answer)

    @property
    def workouts(self):
        return [w for m in self.messages for w in m.get("workouts", [])]

    @property
    def readings(self):
        return [r for m in self.messages for r in m.get("readings", [])]


@pytest.fixture(autouse=True)
def _custom(request):
    # The recorder must be there before Home Assistant is.
    if "recorder_mock" in request.fixturenames:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")


@pytest.fixture(autouse=True)
def _fast():
    with patch.object(outbox, "GATHER_SECONDS", 0), patch.object(outbox, "FIRST_WAIT", 0.01):
        yield


@pytest.fixture
def server(aioclient_mock):
    return Server(aioclient_mock)


def values(entities: dict[str, dict[str, Any]], name="Scale", key="values1") -> ConfigSubentry:
    return ConfigSubentry(
        data=MappingProxyType({"name": name, "entities": entities, "period": 60}),
        subentry_type="values",
        title=name,
        unique_id=None,
        subentry_id=key,
    )


def workout(shared=False, name="Pad", key="workout1", **more) -> ConfigSubentry:
    data = {
        "name": name,
        "activity": "walking",
        "roles": PAD,
        "active_states": ["active"],
        "paused_states": ["paused"],
        "per_workout": True,
        "shared": shared,
        "send_steps": True,
        "min_minutes": 2,
        "break_minutes": 10,
        "expire_hours": 48,
        **more,
    }
    return ConfigSubentry(
        data=MappingProxyType(data),
        subentry_type="workout",
        title=name,
        unique_id=None,
        subentry_id=key,
    )


@pytest.fixture
def make_entry(hass, server):
    async def make(*subentries: ConfigSubentry, title="Anna") -> MockConfigEntry:
        await async_setup_component(hass, "homeassistant", {})
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=title,
            data={"url": ADDRESS, "token": TOKEN, "max_bytes": 4_194_304},
        )
        entry.add_to_hass(hass)
        for subentry in subentries:
            hass.config_entries.async_add_subentry(entry, subentry)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return make


@pytest.fixture
def settle(hass):
    """Lets background tasks send what waits."""

    async def _settle():
        for _ in range(20):
            await hass.async_block_till_done()
            # Not asyncio.sleep, because the clock can be frozen.
            await asyncio.get_running_loop().run_in_executor(None, time.sleep, 0.005)

    return _settle


def show_pad(hass, state, seconds=None, speed=None):
    """Set the states of the pad: 1 m/s, 2 steps per second."""
    if seconds is not None:
        figures = {
            "duration": seconds,
            "distance": seconds / 1000,
            "steps": seconds * 2,
            "calories": seconds // 10,
        }
        for role, value in figures.items():
            hass.states.async_set(PAD[role], str(value), {"unit_of_measurement": UNITS[role]})
    if speed is None:
        speed = 3.6 if state == "active" else 0
    if state == "unavailable":
        for entity in PAD.values():
            hass.states.async_set(entity, state)
        return
    hass.states.async_set(PAD["speed"], str(speed), {"unit_of_measurement": "km/h"})
    hass.states.async_set(PAD["state"], state)
