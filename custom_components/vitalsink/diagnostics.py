"""Diagnostics without health data, names or addresses.

Nothing is removed here. Only what is harmless is put in, so a new field cannot leak.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    CONF_ACTIVITY,
    CONF_BREAK_MINUTES,
    CONF_DAILY,
    CONF_ENTITIES,
    CONF_EXPIRE_HOURS,
    CONF_MAX_BYTES,
    CONF_METRIC,
    CONF_MIN_MINUTES,
    CONF_PER_WORKOUT,
    CONF_PERIOD,
    CONF_ROLES,
    CONF_SEND_STEPS,
    CONF_SHARED,
)
from .runtime import VitalsinkEntry
from .sources import Source, WorkoutSource


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VitalsinkEntry
) -> dict[str, Any]:
    """Return counts, kinds and settings."""
    runtime = entry.runtime_data
    outbox = runtime.outbox
    waiting = Counter("workout" if i.workout else i.readings[0]["metric"] for i in outbox)
    return {
        "max_bytes": entry.data[CONF_MAX_BYTES],
        "problem": str(runtime.sender.problem),
        "waiting": dict(waiting),
        "refused": [refused["reason"] for refused in outbox.refused],
        "dropped": outbox.dropped,
        "left_out": outbox.left_out,
        "sent_before": outbox.last_sent is not None,
        "sources": [_source(source) for source in runtime.sources.values()],
    }


def _source(source: Source) -> dict[str, Any]:
    config = source.subentry.data
    if isinstance(source, WorkoutSource):
        keys = (
            CONF_ACTIVITY,
            CONF_PER_WORKOUT,
            CONF_SHARED,
            CONF_SEND_STEPS,
            CONF_MIN_MINUTES,
            CONF_BREAK_MINUTES,
            CONF_EXPIRE_HOURS,
        )
        return {
            "type": "workout",
            "roles": sorted(config[CONF_ROLES]),
            "status": source.status,
            "unanswered": len(source.waiting),
            **{key: config[key] for key in keys},
        }
    return {
        "type": "values",
        "metrics": [
            {"metric": entry[CONF_METRIC], "daily": entry.get(CONF_DAILY)}
            for entry in config[CONF_ENTITIES].values()
        ],
        "period": config.get(CONF_PERIOD),
    }
