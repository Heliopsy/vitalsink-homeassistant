"""Finds workouts in what a machine reports.

Plain Python on purpose: live changes and changes from the recorder go through the same code.
All times are passed in, nothing here looks at the clock.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import tzinfo
from enum import StrEnum
from typing import Any

from .counters import Meter
from .model import Item, local, utc

LOST_LIMIT = 30 * 60
# After connecting, a machine may say "stopped" before it says what it really does.
_SETTLE_SECONDS = 60
# The entities of one device change one after the other, sometimes the counters first.
_SAME_MOMENT = 5
# Without a state or a speed, a counter that stands still this long means a break.
_STILL_SECONDS = 90
_CURVE_STEP = 10
_CURVE_POINTS = 1000
_KEEP_CHANGE_EVERY = 5


class Activity(StrEnum):
    """What the machine does."""

    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"
    LOST = "lost"


class Role(StrEnum):
    """What an entity of the machine tells. Values are in the unit named here."""

    STATE = "state"
    SPEED = "speed"  # m/s
    HEART_RATE = "heart_rate"  # bpm
    DURATION = "duration"  # s
    DISTANCE = "distance"  # m
    STEPS = "steps"
    CALORIES = "calories"  # kcal


COUNTERS = (Role.DURATION, Role.DISTANCE, Role.STEPS, Role.CALORIES)
# Roles that can tell alone whether the machine runs.
TELLS_ACTIVITY = (Role.STATE, Role.SPEED, Role.DURATION, Role.DISTANCE, Role.STEPS)


@dataclass(frozen=True)
class Workout:
    """A finished workout."""

    start: float
    end: float
    active_seconds: float
    totals: dict[str, float]
    steps: int
    curve: list[dict[str, float]]

    @property
    def id(self) -> str:
        """Return the id, the same for every calculation from the same data."""
        return f"workout@{utc(self.start)}"

    def items(
        self, source: str, activity: str, zone: tzinfo, workout_id: str | None = None
    ) -> list[Item]:
        """Return the records for vitalsink."""
        workout_id = workout_id or self.id
        start, end = local(self.start, zone), local(math.ceil(self.end), zone)
        workout = {
            "id": workout_id,
            "activity": activity,
            "start": start,
            "end": end,
            "details": {"totals": self.totals, "curve": self.curve},
        }
        items = [Item(source, workout_id, workout=workout)]
        if self.steps > 0:
            steps_id = f"steps@{workout_id}"
            reading = {
                "id": steps_id,
                "metric": "steps",
                "value": self.steps,
                "unit": "count",
                "start": start,
                "end": end,
            }
            items.append(Item(source, steps_id, (reading,)))
        return items


class Detector:
    """A small state machine: idle, running, break."""

    def __init__(
        self,
        roles: set[str],
        break_limit: float,
        per_workout: bool,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Set per_workout if the counters of the machine start at 0 for each workout."""
        data = data or {}
        self._roles = roles
        self._break_limit = break_limit
        self._per_workout = per_workout
        self._meters = {
            role: Meter(data.get("meters", {}).get(role)) for role in COUNTERS if role in roles
        }
        self._now: dict[str, float | None] = dict(data.get("now", {}))
        self._recent: dict[str, list[float]] = dict(data.get("recent", {}))
        self._last_end: float = data.get("last_end", 0)
        self._session: dict[str, Any] | None = data.get("session")

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {
            "meters": {role: meter.as_dict() for role, meter in self._meters.items()},
            "now": self._now,
            "recent": self._recent,
            "last_end": self._last_end,
            "session": self._session,
        }

    @property
    def status(self) -> str:
        """Return "idle", "running" or "break"."""
        if self._session is None:
            return "idle"
        return "running" if self._session["gap"] is None else "break"

    @property
    def started(self) -> float | None:
        """Return when the current workout started."""
        return self._session["start"] if self._session else None

    @property
    def deadline(self) -> float | None:
        """Return when the current break ends the workout."""
        if self._session is None or self._session["gap"] is None:
            return None
        gap = self._session["gap"]
        limit = LOST_LIMIT if gap["kind"] == Activity.LOST else self._break_limit
        return float(max(gap["since"] + limit, gap["settled"]))

    def tick(self, now: float) -> Workout | None:
        """End the workout if the break was too long."""
        deadline = self.deadline
        if self._session is None or deadline is None or now < deadline:
            return None
        return self._finish(self._session)

    def resume_after_restart(self, now: float, seen: float) -> None:
        """Go on with stored data. Nothing is known about the time since "seen"."""
        session = self._session
        if session is None:
            return
        if session["gap"] is None:
            self._set_activity(max(seen, session["start"]), Activity.LOST)
        # The other integrations need a moment to connect.
        session["gap"]["settled"] = now + 2 * _SETTLE_SECONDS

    def feed(self, ts: float, role: str, value: float | Activity | None) -> Workout | None:
        """Take a change. None means that the entity is unavailable."""
        done = self.tick(ts)
        if role == Role.STATE:
            self._set_activity(ts, Activity(str(value)) if value is not None else Activity.LOST)
        elif role in COUNTERS:
            if isinstance(value, (int, float)):
                self._count(ts, role, value)
        elif role in (Role.SPEED, Role.HEART_RATE):
            if role == Role.HEART_RATE and not value:
                value = None  # 0 without a chest strap
            self._now[role] = value  # type: ignore[assignment]
            if role == Role.SPEED and Role.STATE not in self._roles:
                if value is None:
                    self._set_activity(ts, Activity.LOST)
                else:
                    active = value > 0  # type: ignore[operator]
                    self._set_activity(ts, Activity.ACTIVE if active else Activity.STOPPED)
            self._note(ts)
        return done

    def _count(self, ts: float, role: str, value: float) -> None:
        meter = self._meters.get(role)  # type: ignore[call-overload]
        if meter is None or value < 0:
            return
        increase = meter.feed(ts, value, first=value if self._per_workout else 0)
        if not increase:
            return
        if self._activity_from_counters and increase > 0:
            self._moved(ts)
        if self._session is None:
            self._recent[role] = [ts, increase]
        else:
            self._add(self._session, ts, role, increase)

    @property
    def _activity_from_counters(self) -> bool:
        return Role.STATE not in self._roles and Role.SPEED not in self._roles

    def _moved(self, ts: float) -> None:
        """Take an increase as a sign of life, for machines without state and speed."""
        session = self._session
        if session is None:
            session = self._start(ts)
        elif session["gap"] and ts - session["gap"]["since"] <= _STILL_SECONDS:
            session["active"] += ts - session["gap"]["since"]
        session["gap"] = {"since": ts, "kind": Activity.STOPPED, "settled": 0}

    def _add(self, session: dict[str, Any], ts: float, role: str, increase: float) -> None:
        first = role not in session["totals"]
        session["totals"][role] = max(0, session["totals"].get(role, 0) + increase)
        if role == Role.DURATION and first:
            # It ran before anybody saw it, for example because Bluetooth connected late.
            missed = increase - (ts - session["start"])
            if missed > _SETTLE_SECONDS:
                session["start"] = max(session["start"] - missed, self._last_end)

    def _set_activity(self, ts: float, activity: Activity) -> None:
        session = self._session
        if session is None:
            if activity is Activity.ACTIVE:
                self._start(ts)
            return
        gap = session["gap"]
        if activity is Activity.ACTIVE:
            if gap is None:
                return
            if gap["kind"] == Activity.LOST:
                session["active"] += ts - gap["since"]
            session["gap"] = None
        elif gap is None:
            session["gap"] = {
                "since": ts,
                "kind": activity,
                "settled": 0,
                "duration": session["totals"].get(Role.DURATION, 0),
            }
            session["active"] += ts - session["running_since"]
        elif gap["kind"] == Activity.LOST and activity is not Activity.LOST:
            # It is back, but does not run now. It may have gone on without us.
            gap["kind"], gap["back"] = activity, ts
            gap["settled"] = max(gap["settled"], ts + _SETTLE_SECONDS)
        if activity is Activity.ACTIVE:
            session["running_since"] = ts
        self._note(ts)

    def _start(self, ts: float) -> dict[str, Any]:
        session: dict[str, Any] = {
            "start": ts,
            "running_since": ts,
            "active": 0,
            "gap": None,
            "totals": {},
            "changes": [],
        }
        for role, (when, increase) in self._recent.items():
            if ts - when <= _SAME_MOMENT:
                self._add(session, ts, role, increase)
        self._recent = {}
        self._session = session
        self._note(ts)
        return session

    def _note(self, ts: float) -> None:
        """Remember speed and pulse for the curve."""
        if self._session is None:
            return
        gap = self._session["gap"]
        if gap and gap["kind"] == Activity.LOST:
            now: list[float | None] = [None, None]
        else:
            speed = self._now.get(Role.SPEED)
            if gap and Role.SPEED in self._roles and not self._activity_from_counters:
                speed = 0
            now = [speed, self._now.get(Role.HEART_RATE)]
        changes = self._session["changes"]
        if changes and changes[-1][1:] == now:
            return
        # The last change of a few seconds is enough, workouts can take hours.
        if len(changes) > 1 and ts - changes[-2][0] < _KEEP_CHANGE_EVERY:
            changes.pop()
        changes.append([ts, *now])

    def _finish(self, session: dict[str, Any]) -> Workout:
        gap, totals = session["gap"], session["totals"]
        start, end = session["start"], gap["since"]
        if "back" in gap:
            unseen = totals.get(Role.DURATION, 0) - gap["duration"]
            end = min(end + max(0, unseen), gap["back"])
        end = max(end, start + 1)
        self._session = None
        self._last_end = end
        curve, average, highest = _curve(session["changes"], start, end)
        details = {
            "distance_m": round(totals.get(Role.DISTANCE, 0), 1),
            "energy_kcal": round(totals.get(Role.CALORIES, 0), 1),
            "avg_hr": average,
            "max_hr": highest,
        }
        return Workout(
            start=start,
            end=end,
            active_seconds=totals.get(Role.DURATION) or session["active"],
            totals={name: value for name, value in details.items() if value > 0},
            steps=round(totals.get(Role.STEPS, 0)),
            curve=curve,
        )


def _curve(
    changes: list[list[Any]], start: float, end: float
) -> tuple[list[dict[str, float]], float, float]:
    """Return points at even steps, and the average and highest pulse."""
    step = max(_CURVE_STEP, math.ceil((end - start) / _CURVE_POINTS))
    points: list[dict[str, float]] = []
    beats = seconds = highest = 0.0
    for i, (ts, _, pulse) in enumerate(changes):
        until = min(changes[i + 1][0] if i + 1 < len(changes) else end, end)
        if pulse and until > ts:
            beats += pulse * (until - ts)
            seconds += until - ts
            highest = max(highest, pulse)
    i = 0
    for t in range(0, math.floor(end - start) + 1, step):
        while i + 1 < len(changes) and changes[i + 1][0] <= start + t:
            i += 1
        if not changes or changes[i][0] > start + t:
            continue
        point: dict[str, float] = {"t": t}
        if changes[i][2] is not None:
            point["hr"] = round(changes[i][2])
        if changes[i][1] is not None:
            point["speed"] = round(changes[i][1], 3)
        if len(point) > 1:
            points.append(point)
    return points, round(beats / seconds, 1) if seconds else 0, round(highest)
