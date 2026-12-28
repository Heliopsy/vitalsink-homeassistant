"""Actions for automations."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .history import async_collect, queue
from .sources import WorkoutSource

_ENTRY = "config_entry_id"

_HISTORY_SCHEMA = probatio.Schema(
    {
        probatio.Required(_ENTRY): cv.string,
        probatio.Required("since"): cv.date,
        probatio.Optional("preview", default=True): cv.boolean,
        probatio.Optional("all_mine", default=False): cv.boolean,
        probatio.Optional("again", default=False): cv.boolean,
    }
)
_ANSWER_SCHEMA = probatio.Schema(
    {probatio.Required("workout"): cv.string, probatio.Required("mine"): cv.boolean}
)


@callback
def async_setup_actions(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        "send_history",
        _send_history,
        schema=_HISTORY_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, "answer_workout", _answer_workout, schema=_ANSWER_SCHEMA)


async def _send_history(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    entry = hass.config_entries.async_get_entry(call.data[_ENTRY])
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    since = datetime.combine(call.data["since"], time(), dt_util.get_default_time_zone())
    preview = await async_collect(
        entry.runtime_data, since, all_mine=call.data["all_mine"], again=call.data["again"]
    )
    if not call.data["preview"]:
        queue(entry.runtime_data, preview)
    response: dict[str, Any] = preview.as_response()
    response["queued"] = not call.data["preview"]
    return response


async def _answer_workout(call: ServiceCall) -> None:
    subentry_id, _, workout_id = call.data["workout"].partition("/")
    for entry in call.hass.config_entries.async_loaded_entries(DOMAIN):
        source = entry.runtime_data.sources.get(subentry_id)
        if isinstance(source, WorkoutSource) and source.answer(call.data["mine"], workout_id):
            return
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_such_workout")
