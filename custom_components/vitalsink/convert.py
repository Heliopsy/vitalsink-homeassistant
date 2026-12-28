"""Reads Home Assistant states for the calculation. Used for live and for past states."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import tzinfo
from typing import Any

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import State
from homeassistant.util.unit_conversion import (
    DistanceConverter,
    DurationConverter,
    EnergyConverter,
    SpeedConverter,
)

from .const import (
    CONF_ACTIVE_STATES,
    CONF_ACTIVITY,
    CONF_BREAK_MINUTES,
    CONF_DAILY,
    CONF_ENTITIES,
    CONF_METRIC,
    CONF_MIN_MINUTES,
    CONF_PAUSED_STATES,
    CONF_PER_WORKOUT,
    CONF_PERIOD,
    CONF_ROLES,
    CONF_SEND_STEPS,
)
from .counters import DayCounter
from .measurements import Measurements
from .metrics import METRICS, Kind, to_base
from .model import Item, number
from .sessions import Activity, Detector, Role, Workout

_CONVERTERS = {
    Role.SPEED: (SpeedConverter, UnitOfSpeed.METERS_PER_SECOND),
    Role.DURATION: (DurationConverter, UnitOfTime.SECONDS),
    Role.DISTANCE: (DistanceConverter, UnitOfLength.METERS),
    Role.CALORIES: (EnergyConverter, UnitOfEnergy.KILO_CALORIE),
}

# Domains with nothing but on and off.
TWO_STATES = ("binary_sensor", "switch", "input_boolean")


def role_accepts(role: str, unit: str | None) -> bool:
    """Tell if an entity with this unit can have a role."""
    if role in _CONVERTERS:
        return unit in _CONVERTERS[Role(role)][0].VALID_UNITS
    if role == Role.STEPS:
        return unit in (None, "", "steps", "step", "count")
    return unit in ("bpm", "BPM", "beats/min")


@dataclass
class ValuesReader:
    """Calculates the readings of one source of values."""

    source: str
    config: Mapping[str, Any]
    zone: tzinfo
    measurements: Measurements
    counters: dict[str, DayCounter]
    units: dict[str, str]

    @classmethod
    def create(
        cls,
        source: str,
        config: Mapping[str, Any],
        zone: tzinfo,
        data: Mapping[str, Any] | None = None,
    ) -> ValuesReader:
        """Go on from stored data."""
        data = data or {}
        stored = data.get("counters", {})
        counters = {}
        for entry in config[CONF_ENTITIES].values():
            metric = entry[CONF_METRIC]
            if METRICS[metric].kind is Kind.COUNTER:
                daily = entry.get(CONF_DAILY, False)
                counters[metric] = DayCounter(daily, zone, stored.get(metric))
        return cls(
            source,
            config,
            zone,
            Measurements(source, zone, config.get(CONF_PERIOD, 60), data.get("measurements")),
            counters,
            dict(data.get("units", {})),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {
            "measurements": self.measurements.as_dict(),
            "counters": {metric: counter.as_dict() for metric, counter in self.counters.items()},
            "units": self.units,
        }

    def feed(self, ts: float, state: State, *, seed: bool = False) -> tuple[list[Item], list[str]]:
        """Take a state. Return finished readings, and the day of a counter that changed."""
        metric = self.config[CONF_ENTITIES][state.entity_id][CONF_METRIC]
        value = number(state.state)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if value is None or (known := METRICS[metric].units.get(unit or "")) is None:
            return [], []
        if counter := self.counters.get(metric):
            base = to_base(metric, value, unit)
            if base is None:
                return [], []
            self.units[metric] = base[1]
            day = counter.feed(ts, base[0])
            return [], [f"{metric}/{day}"] if day else []
        if seed:
            self.measurements.seed(metric, value, known)
            return [], []
        return self.measurements.feed(ts, metric, value, known), []

    def total(self, change: str) -> Item | None:
        """Return the reading for a changed day, named "<metric>/<day>"."""
        metric, day = change.split("/")
        return self.counters[metric].item(self.source, metric, self.units[metric], day)


@dataclass
class WorkoutReader:
    """Calculates the workouts of one machine."""

    source: str
    config: Mapping[str, Any]
    zone: tzinfo
    detector: Detector

    @classmethod
    def create(
        cls,
        source: str,
        config: Mapping[str, Any],
        zone: tzinfo,
        data: Mapping[str, Any] | None = None,
    ) -> WorkoutReader:
        """Go on from stored data."""
        detector = Detector(
            set(config[CONF_ROLES]),
            config[CONF_BREAK_MINUTES] * 60,
            config[CONF_PER_WORKOUT],
            dict(data) if data else None,
        )
        return cls(source, config, zone, detector)

    def _value(self, role: str, state: State | None) -> float | Activity | None:
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        if role == Role.STATE:
            if state.entity_id.partition(".")[0] in TWO_STATES:
                return Activity.ACTIVE if state.state == STATE_ON else Activity.STOPPED
            if state.state in self.config[CONF_ACTIVE_STATES]:
                return Activity.ACTIVE
            if state.state in self.config[CONF_PAUSED_STATES]:
                return Activity.PAUSED
            return Activity.STOPPED
        value = number(state.state)
        if value is not None and role in _CONVERTERS:
            converter, target = _CONVERTERS[Role(role)]
            unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
            if unit not in converter.VALID_UNITS:
                return None
            return converter.convert(value, unit, target)
        return value

    def feed(self, ts: float, entity_id: str, state: State | None) -> list[Workout]:
        """Take a state and return finished workouts."""
        done = []
        for role, entity in self.config[CONF_ROLES].items():
            if entity == entity_id and (
                workout := self.detector.feed(ts, role, self._value(role, state))
            ):
                done.append(workout)
        return done

    def long_enough(self, workout: Workout) -> bool:
        """Tell a workout from an accidental start."""
        return bool(workout.active_seconds >= self.config[CONF_MIN_MINUTES] * 60)

    def items(self, workout: Workout, workout_id: str | None = None) -> list[Item]:
        """Return the records of a workout."""
        items = workout.items(self.source, self.config[CONF_ACTIVITY], self.zone, workout_id)
        return items if self.config[CONF_SEND_STEPS] else items[:1]


def entities_of(config: Mapping[str, Any]) -> list[str]:
    """Return the entities that a source reads."""
    if CONF_ROLES in config:
        return sorted(set(config[CONF_ROLES].values()))
    return list(config[CONF_ENTITIES])


def ordered(states: Iterable[State]) -> list[State]:
    """Return states in the order in which they came."""
    return sorted(states, key=lambda state: state.last_changed_timestamp)


def with_entity_renamed(config: Mapping[str, Any], old: str, new: str) -> dict[str, Any]:
    """Return the settings of a source after an entity got another id."""
    data = dict(config)
    if CONF_ROLES in data:
        data[CONF_ROLES] = {r: new if e == old else e for r, e in data[CONF_ROLES].items()}
    else:
        data[CONF_ENTITIES] = {new if e == old else e: c for e, c in data[CONF_ENTITIES].items()}
    return data
