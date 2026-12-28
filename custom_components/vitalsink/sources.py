"""Listens to entities and passes on what is ready."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import CONF_EXPIRE_HOURS, CONF_SHARED, DOMAIN, SUBENTRY_WORKOUT
from .convert import ValuesReader, WorkoutReader, entities_of, ordered
from .ledger import Fate, Ledger
from .model import Item
from .sessions import Workout

if TYPE_CHECKING:
    from .runtime import Runtime

# A counter changes all the time, but its day is one record. This often is enough.
COUNTER_SECONDS = 15 * 60


class Source:
    """Something that is sent, from one subentry."""

    def __init__(self, runtime: Runtime, subentry: ConfigSubentry) -> None:
        """Prepare, but do not listen yet."""
        self.runtime = runtime
        self.hass: HomeAssistant = runtime.hass
        self.subentry = subentry
        self.name: str = subentry.data[CONF_NAME]
        self.entities = entities_of(subentry.data)
        self.listeners: list[Callable[[], None]] = []
        self._timer: CALLBACK_TYPE | None = None
        self._stop: CALLBACK_TYPE | None = None

    @property
    def zone(self) -> ZoneInfo:
        """Return the time zone of the home."""
        return ZoneInfo(self.hass.config.time_zone)

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        raise NotImplementedError

    @callback
    def start(self) -> None:
        """Listen from now on."""
        self._stop = async_track_state_change_event(self.hass, self.entities, self._changed)

    @callback
    def stop(self) -> None:
        """Do not listen any more."""
        if self._stop:
            self._stop()
            self._stop = None
        self._cancel_timer()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        raise NotImplementedError

    @callback
    def _tick(self) -> None:
        raise NotImplementedError

    @callback
    def _wake_at(self, ts: float | None) -> None:
        self._cancel_timer()
        if ts is None:
            return

        @callback
        def _fire(_now: Any) -> None:
            self._timer = None
            self._tick()

        self._timer = async_call_later(self.hass, max(0.1, ts - time.time()), _fire)

    @callback
    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    @callback
    def _tell_entities(self) -> None:
        for listener in list(self.listeners):
            listener()


class ValuesSource(Source):
    """Measurements and counters."""

    def __init__(self, runtime: Runtime, subentry: ConfigSubentry, data: dict[str, Any]) -> None:
        """Go on from stored data."""
        super().__init__(runtime, subentry)
        self.reader = ValuesReader.create(self.name, subentry.data, self.zone, data)
        self._changes: set[str] = set(data.get("changes", []))
        self._totals_due: float | None = time.time() if self._changes else None
        self._new = not data

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {**self.reader.as_dict(), "changes": sorted(self._changes)}

    @callback
    def start(self) -> None:
        """Listen from now on."""
        super().start()
        states = [s for entity in self.entities if (s := self.hass.states.get(entity))]
        for state in ordered(states):
            # What a scale shows at setup is old. History can send it with its real time.
            self._take(state.last_changed_timestamp, state, seed=self._new)
        self._plan()

    @callback
    def stop(self) -> None:
        """Do not listen any more, and queue what is ready."""
        super().stop()
        self._queue_totals()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        if state := event.data["new_state"]:
            self._take(state.last_changed_timestamp, state)
            self._plan()

    @callback
    def _take(self, ts: float, state: Any, *, seed: bool = False) -> None:
        items, changes = self.reader.feed(ts, state, seed=seed)
        self.runtime.add(items)
        if changes:
            self._changes.update(changes)
            if self._totals_due is None:
                self._totals_due = time.time() + COUNTER_SECONDS
        self.runtime.save()

    @callback
    def _plan(self) -> None:
        due = [t for t in (self.reader.measurements.next_due, self._totals_due) if t is not None]
        self._wake_at(min(due, default=None))

    @callback
    def _tick(self) -> None:
        self.runtime.add(self.reader.measurements.settle(time.time()))
        if self._totals_due is not None and time.time() >= self._totals_due:
            self._queue_totals()
        self._plan()

    @callback
    def _queue_totals(self) -> None:
        changes, self._changes, self._totals_due = sorted(self._changes), set(), None
        self.runtime.add(item for c in changes if (item := self.reader.total(c)))


class WorkoutSource(Source):
    """One machine."""

    def __init__(self, runtime: Runtime, subentry: ConfigSubentry, data: dict[str, Any]) -> None:
        """Go on from stored data."""
        super().__init__(runtime, subentry)
        self.reader = WorkoutReader.create(
            self.name, subentry.data, self.zone, data.get("detector")
        )
        self.ledger = Ledger(data.get("ledger"))
        self.waiting: list[dict[str, Any]] = list(data.get("waiting", []))
        self.shared: bool = subentry.data[CONF_SHARED]
        self.event_listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self._seen: float = data.get("seen", 0)
        if self._seen:
            self.reader.detector.resume_after_restart(time.time(), self._seen)

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {
            "detector": self.reader.detector.as_dict(),
            "ledger": self.ledger.as_dict(),
            "waiting": self.waiting,
            "seen": self._seen,
        }

    @property
    def status(self) -> str:
        """Return what the machine does."""
        return self.reader.detector.status

    @callback
    def start(self) -> None:
        """Listen from now on."""
        super().start()
        states = [s for entity in self.entities if (s := self.hass.states.get(entity))]
        for state in ordered(states):
            ts = max(state.last_changed_timestamp, self._seen)
            self._take(ts, state.entity_id, state)
        self._plan()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        ts = state.last_changed_timestamp if state else event.time_fired_timestamp
        self._take(ts, event.data["entity_id"], state)
        self._plan()

    @callback
    def _take(self, ts: float, entity_id: str, state: Any) -> None:
        status = self.status
        ts = max(ts, self._seen)
        for workout in self.reader.feed(ts, entity_id, state):
            self._finished(workout)
        self._seen = ts
        if self.status != status:
            self._tell_entities()
        self.runtime.save()

    @callback
    def _plan(self) -> None:
        due = [w["expires"] for w in self.waiting]
        if (deadline := self.reader.detector.deadline) is not None:
            due.append(deadline)
        self._wake_at(min(due, default=None))

    @callback
    def _tick(self) -> None:
        now = time.time()
        if workout := self.reader.detector.tick(now):
            self._finished(workout)
        for waiting in [w for w in self.waiting if w["expires"] <= now]:
            self._settle(waiting, Fate.EXPIRED)
        self._tell_entities()
        self._plan()

    @callback
    def _finished(self, workout: Workout) -> None:
        if not self.reader.long_enough(workout):
            return
        items = self.reader.items(workout)
        if self.shared:
            waiting = {
                "id": workout.id,
                "start": workout.start,
                "end": workout.end,
                "expires": time.time() + self.subentry.data[CONF_EXPIRE_HOURS] * 3600,
                "items": [item.as_dict() for item in items],
            }
            self.waiting.append(waiting)
            self.ledger.note(workout.id, workout.start, workout.end, Fate.WAITING)
            self._tell("finished", waiting)
            self.hass.async_create_task(self._ask(waiting), eager_start=False)
        else:
            self.send(workout.id, workout.start, workout.end, items)
            self._tell("finished", {"id": workout.id, "start": workout.start, "end": workout.end})
        self.runtime.save(at_once=True)
        self._tell_entities()

    @callback
    def send(self, workout_id: str, start: float, end: float, items: list[Item]) -> None:
        """Queue a workout."""
        self.ledger.note(workout_id, start, end, Fate.SENT)
        self.runtime.add(items)

    @callback
    def answer(self, mine: bool, workout_id: str | None = None) -> bool:
        """Take the answer for one workout, or for the oldest that waits."""
        for waiting in self.waiting:
            if workout_id in (None, waiting["id"]):
                break
        else:
            return False
        self._settle(waiting, Fate.SENT if mine else Fate.DROPPED)
        if mine:
            self._drop_for_others(waiting)
        self._plan()
        return True

    @callback
    def _settle(self, waiting: dict[str, Any], fate: Fate) -> None:
        self.waiting.remove(waiting)
        if fate is Fate.SENT:
            items = [Item.from_dict(item) for item in waiting["items"]]
            self.send(waiting["id"], waiting["start"], waiting["end"], items)
        else:
            self.ledger.note(waiting["id"], waiting["start"], waiting["end"], fate)
        self._tell("confirmed" if fate is Fate.SENT else str(fate), waiting)
        persistent_notification.async_dismiss(self.hass, self._notification_id(waiting))
        self.runtime.save(at_once=True)
        self._tell_entities()

    @callback
    def _drop_for_others(self, mine: dict[str, Any]) -> None:
        """One workout belongs to one person. Others have the same machine in their own entry."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.state is not ConfigEntryState.LOADED:
                continue
            for source in entry.runtime_data.sources.values():
                if (
                    not isinstance(source, WorkoutSource)
                    or source is self
                    or not set(source.entities) & set(self.entities)
                ):
                    continue
                for waiting in list(source.waiting):
                    if waiting["start"] < mine["end"] and mine["start"] < waiting["end"]:
                        source._settle(waiting, Fate.DROPPED)

    @callback
    def _tell(self, event_type: str, workout: dict[str, Any]) -> None:
        data = {
            "workout": self.public_id(workout["id"]),
            "start": dt_util.utc_from_timestamp(workout["start"]).isoformat(),
            "minutes": round((workout["end"] - workout["start"]) / 60),
        }
        for listener in list(self.event_listeners):
            listener(event_type, data)

    def public_id(self, workout_id: str) -> str:
        """Return the id for automations, unique in this home."""
        return f"{self.subentry.subentry_id}/{workout_id}"

    def _notification_id(self, waiting: dict[str, Any]) -> str:
        return f"{DOMAIN}_{self.public_id(waiting['id'])}"

    async def _ask(self, waiting: dict[str, Any]) -> None:
        texts = await async_get_translations(
            self.hass, self.hass.config.language, "exceptions", [DOMAIN]
        )
        start = dt_util.as_local(dt_util.utc_from_timestamp(waiting["start"]))
        placeholders = {
            "source": self.name,
            "time": start.strftime("%Y-%m-%d %H:%M"),
            "minutes": str(round((waiting["end"] - waiting["start"]) / 60)),
        }
        if waiting not in self.waiting:
            return  # answered in the meantime
        text = {
            key: texts[f"component.{DOMAIN}.exceptions.{key}.message"].format(**placeholders)
            for key in ("who_title", "who_text")
        }
        persistent_notification.async_create(
            self.hass, text["who_text"], text["who_title"], self._notification_id(waiting)
        )


def create_source(runtime: Runtime, subentry: ConfigSubentry, data: dict[str, Any]) -> Source:
    """Return the source for a subentry."""
    if subentry.subentry_type == SUBENTRY_WORKOUT:
        return WorkoutSource(runtime, subentry, data)
    return ValuesSource(runtime, subentry, data)
