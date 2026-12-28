"""Remembers what became of each workout, so that none is sent twice or by mistake."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from .sessions import Workout

_KEEP = 2000


class Fate(StrEnum):
    """What became of a workout."""

    SENT = "sent"
    WAITING = "waiting"
    DROPPED = "dropped"
    EXPIRED = "expired"


class Ledger:
    """Workouts of one machine, without health data."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Go on from stored data."""
        self._workouts: dict[str, list[Any]] = dict(data or {})

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        newest = sorted(self._workouts.items(), key=lambda entry: entry[1][0])[-_KEEP:]
        return dict(newest)

    def note(self, workout_id: str, start: float, end: float, fate: Fate) -> None:
        """Remember a workout."""
        self._workouts[workout_id] = [start, end, fate]

    def find(self, workout: Workout) -> tuple[str, Fate] | None:
        """Return the known workout with this id or at the same time."""
        if known := self._workouts.get(workout.id):
            return workout.id, Fate(known[2])
        for workout_id, (start, end, fate) in self._workouts.items():
            if workout.start < end and start < workout.end:
                return workout_id, Fate(fate)
        return None
