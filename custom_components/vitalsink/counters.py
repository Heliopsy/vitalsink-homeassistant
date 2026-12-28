"""Counters that start again, and totals per day."""

from __future__ import annotations

from datetime import datetime, time, timedelta, tzinfo
from typing import Any

from .model import Item, local

# Some integrations report 0 for a moment after connecting, then the real value again.
_GLITCH_SECONDS = 60
# Home Assistant's own statistics use the same limit: a smaller fall is a correction.
_CORRECTION = 0.9
# Phones deliver the last steps of a day after midnight.
_LATE_HOURS = 3
_KEEP_DAYS = 400


class Meter:
    """Turns the values of a counter into increases."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Go on from stored data."""
        data = data or {}
        self.last: float | None = data.get("last")
        self._high: float | None = data.get("high")
        self._fell_at: float = data.get("fell_at", 0)
        self._since_fall: float = data.get("since_fall", 0)

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {
            "last": self.last,
            "high": self._high,
            "fell_at": self._fell_at,
            "since_fall": self._since_fall,
        }

    def restart(self, value: float) -> float:
        """Count from 0 again, whatever was there before."""
        self.last, self._high = value, None
        return value

    def feed(self, ts: float, value: float, first: float = 0) -> float:
        """Return the increase. "first" is the answer when no earlier value is known."""
        last = self.last
        if last is None:
            self.last = value
            return first
        if self._high is not None and ts - self._fell_at > _GLITCH_SECONDS:
            self._high = None
        if self._high is not None and value >= self._high:
            # It was never reset. Take back what was counted since the fall.
            increase = value - self._high - self._since_fall
            self._high = None
        elif value >= last:
            increase = value - last
            if increase:
                # It climbs again, so it did start again. A glitch jumps back at once.
                self._high = None
        elif value > 0 and value >= last * _CORRECTION:
            return 0
        else:
            increase = value
            if self._high is None:
                self._high, self._fell_at, self._since_fall = last, ts, 0
            self._since_fall += increase
        self.last = value
        return increase


class DayCounter:
    """Adds up one metric per local day."""

    def __init__(self, daily: bool, zone: tzinfo, data: dict[str, Any] | None = None) -> None:
        """Set daily if the counter itself starts at 0 every day."""
        data = data or {}
        self._daily = daily
        self._zone = zone
        self._meter = Meter(data.get("meter"))
        self._day: str | None = data.get("day")
        self.days: dict[str, float] = dict(data.get("days", {}))
        self.until: dict[str, float] = dict(data.get("until", {}))

    @property
    def fresh(self) -> bool:
        """Tell if no value was seen yet."""
        return self._meter.last is None

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        keep = sorted(self.days)[-_KEEP_DAYS:]
        return {
            "meter": self._meter.as_dict(),
            "day": self._day,
            "days": {day: self.days[day] for day in keep},
            "until": {day: self.until[day] for day in keep if day in self.until},
        }

    def feed(self, ts: float, value: float) -> str | None:
        """Take a new value and return the day whose total changed."""
        when = datetime.fromtimestamp(ts, self._zone)
        day = when.date().isoformat()
        last = self._meter.last
        if value < 0 or value == last:
            return None
        yesterday = (when.date() - timedelta(days=1)).isoformat()
        if not self._daily or last is None or self._day in (None, day):
            increase = self._meter.feed(ts, value, first=value if self._daily else 0)
        elif value > last and when.hour < _LATE_HOURS and self._day == yesterday:
            day = yesterday
            increase = self._meter.feed(ts, value)
        else:
            increase = self._meter.restart(value)
        self._day = day
        if increase == 0 and day not in self.days:
            return None
        self.days[day] = max(0, self.days.get(day, 0) + increase)
        self.until[day] = max(ts, self.until.get(day, 0))
        return day if increase else None

    def raise_to(self, day: str, total: float, until: float) -> None:
        """Take a total from history if it is higher than the known one."""
        if total > self.days.get(day, 0):
            self.days[day] = total
            self.until[day] = max(until, self.until.get(day, 0))

    def item(self, source: str, metric: str, unit: str, day: str) -> Item | None:
        """Return the reading for one day."""
        total = round(self.days.get(day, 0), 3)
        if total <= 0:
            return None
        date = datetime.fromisoformat(day).date()
        start = datetime.combine(date, time(), self._zone).timestamp()
        # A late value of yesterday arrives today, but the day ended at midnight.
        next_day = datetime.combine(date + timedelta(days=1), time(), self._zone).timestamp()
        end = min(max(self.until.get(day, start), start + 1), next_day - 1)
        reading_id = f"{metric}@day-{day}"
        return Item(
            source,
            reading_id,
            (
                {
                    "id": reading_id,
                    "metric": metric,
                    "value": total,
                    "unit": unit,
                    "start": local(start, self._zone),
                    "end": local(end, self._zone),
                },
            ),
        )
