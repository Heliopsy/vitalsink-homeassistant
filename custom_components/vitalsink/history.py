"""Sends what the recorder still holds."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.recorder import history as recorder_history
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .convert import ValuesReader, WorkoutReader, ordered
from .ledger import Fate
from .model import Item
from .runtime import Runtime
from .sessions import Workout
from .sources import Source, ValuesSource, WorkoutSource


@dataclass
class _Found:
    """What one source has to send."""

    source: Source
    items: list[Item] = field(default_factory=list)
    reader: ValuesReader | None = None
    changes: set[str] = field(default_factory=set)
    workouts: list[Workout] = field(default_factory=list)


@dataclass
class Preview:
    """What would be sent. Nothing is queued yet."""

    values: int = 0
    days: int = 0
    workouts: list[tuple[str, float, float]] = field(default_factory=list)
    already_sent: int = 0
    shared: int = 0
    records: int = 0
    found: list[_Found] = field(default_factory=list)
    _workouts: list[tuple[WorkoutSource, str, Workout, list[Item]]] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        """Tell if there is nothing to send."""
        return not (self.values or self.days or self.workouts)

    def as_response(self) -> dict[str, Any]:
        """Return the answer of the action, without measured values."""
        return {
            "values": self.values,
            "daily_totals": self.days,
            "workouts": [
                {
                    "source": source,
                    "start": dt_util.as_local(dt_util.utc_from_timestamp(start)).isoformat(),
                    "minutes": round((end - start) / 60),
                }
                for source, start, end in self.workouts
            ],
            "workouts_already_sent": self.already_sent,
            "workouts_of_shared_machines_left_out": self.shared,
        }


def _read(
    hass: HomeAssistant, sources: list[Source], start: datetime, end: datetime
) -> list[_Found]:
    """Go through the recorder day by day. Runs in the executor of the recorder."""
    result = []
    since = start.timestamp()
    for source in sources:
        found = _Found(source)
        reader: ValuesReader | WorkoutReader
        if isinstance(source, WorkoutSource):
            reader = WorkoutReader.create(source.name, source.subentry.data, source.zone)
        else:
            reader = ValuesReader.create(source.name, source.subentry.data, source.zone)
        day = start
        while day < end:
            until = min(day + timedelta(days=1), end)
            by_entity = recorder_history.get_significant_states(
                hass,
                day,
                until,
                source.entities,
                include_start_time_state=day == start,
                significant_changes_only=False,
            )
            states = [s for many in by_entity.values() for s in many if isinstance(s, State)]
            for state in ordered(states):
                _feed(found, reader, state, since)
            day = until
        now = end.timestamp()
        if isinstance(reader, WorkoutReader):
            if workout := reader.detector.tick(now):
                found.workouts.append(workout)
            # A workout that was already running at the start of the period is not complete.
            found.workouts = [
                w for w in found.workouts if w.start > since and reader.long_enough(w)
            ]
        else:
            found.items += reader.measurements.settle(now)
            found.reader = reader
            first_day = start.date().isoformat()
            found.changes = {c for c in found.changes if c.partition("/")[2] >= first_day}
        result.append(found)
    return result


def _feed(found: _Found, reader: ValuesReader | WorkoutReader, state: State, since: float) -> None:
    ts = state.last_changed_timestamp
    before = ts <= since
    if isinstance(reader, WorkoutReader):
        found.workouts += reader.feed(ts, state.entity_id, state)
    else:
        # The state at the start belongs to the time before.
        items, changes = reader.feed(ts - 1 if before else ts, state, seed=before)
        found.items += items
        found.changes.update(changes)


async def async_collect(
    runtime: Runtime, since: datetime, *, all_mine: bool = False, again: bool = False
) -> Preview:
    """Find out what would be sent since a time."""
    hass = runtime.hass
    if "recorder" not in hass.config.components:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_recorder")
    end = dt_util.now()
    if since >= end:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="future")
    sources = [source for source in runtime.sources.values() if source.entities]
    preview = Preview()
    preview.found = await get_instance(hass).async_add_executor_job(
        _read, hass, sources, since, end
    )
    for found in preview.found:
        source = found.source
        preview.values += len(found.items)
        preview.days += len(found.changes)
        preview.records += len(found.items) + len(found.changes)
        if isinstance(source, WorkoutSource):
            _sort_workouts(preview, source, found.workouts, all_mine=all_mine, again=again)
    return preview


def _sort_workouts(
    preview: Preview,
    source: WorkoutSource,
    workouts: list[Workout],
    *,
    all_mine: bool,
    again: bool,
) -> None:
    for workout in workouts:
        known = source.ledger.find(workout)
        if known and known[1] is Fate.SENT and not again:
            preview.already_sent += 1
            continue
        if known and known[1] is not Fate.SENT:
            preview.shared += 1  # waits for an answer, or was not theirs
            continue
        if source.shared and not known and not all_mine:
            preview.shared += 1
            continue
        # The same workout keeps its id, even if the recorder sees the start differently.
        workout_id = known[0] if known else workout.id
        items = source.reader.items(workout, workout_id)
        preview.workouts.append((source.name, workout.start, workout.end))
        preview.records += len(items)
        preview._workouts.append((source, workout_id, workout, items))


def queue(runtime: Runtime, preview: Preview) -> None:
    """Queue what a preview has shown."""
    if preview.records > runtime.room:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="too_much")
    for found in preview.found:
        runtime.add(found.items)
        live = found.source
        if found.reader is None or not isinstance(live, ValuesSource):
            continue
        for change in sorted(found.changes):
            metric, day = change.split("/")
            past = found.reader.counters[metric]
            counter = live.reader.counters[metric]
            live.reader.units[metric] = found.reader.units[metric]
            counter.raise_to(day, past.days[day], past.until.get(day, time.time()))
            if item := live.reader.total(change):
                runtime.add([item])
    for source, workout_id, workout, items in preview._workouts:
        source.send(workout_id, workout.start, workout.end, items)
    runtime.save(at_once=True)
