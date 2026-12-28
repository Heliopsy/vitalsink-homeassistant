"""Single measurements, from a weight to a pulse."""

from __future__ import annotations

from datetime import tzinfo
from typing import Any

from .metrics import BLOOD_PRESSURE, METRICS, Kind, usable
from .model import Item, local, utc

# A scale shows several values until it has settled, and the two halves of a blood
# pressure arrive one after the other.
SETTLE_SECONDS = 10


def _group(metric: str) -> str:
    return "blood_pressure" if metric in BLOOD_PRESSURE else metric


class Measurements:
    """Turns changes of values into readings."""

    def __init__(
        self, source: str, zone: tzinfo, period: int, data: dict[str, Any] | None = None
    ) -> None:
        """Go on from stored data. "period" thins out values that change all the time."""
        data = data or {}
        self._source = source
        self._zone = zone
        self._period = max(1, period)
        self._last: dict[str, list[Any]] = dict(data.get("last", {}))  # metric: [value, unit]
        self._slot: dict[str, int] = dict(data.get("slot", {}))
        self._settling: dict[str, float] = dict(data.get("settling", {}))

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {"last": self._last, "slot": self._slot, "settling": self._settling}

    def knows(self, metric: str) -> bool:
        """Tell if a value was seen before."""
        return metric in self._last

    def seed(self, metric: str, value: float, unit: str) -> None:
        """Remember a value that was there before, without sending it."""
        self._last[metric] = [value, unit]

    def feed(self, ts: float, metric: str, value: float, unit: str) -> list[Item]:
        """Take a new value and return what is ready."""
        ready = self.settle(ts)
        if not usable(metric, value) or self._last.get(metric) == [value, unit]:
            return ready
        self._last[metric] = [value, unit]
        if METRICS[metric].kind is Kind.FLOW:
            slot = int(ts // self._period)
            if self._slot.get(metric) != slot:
                self._slot[metric] = slot
                ready.append(self._item(metric, ts))
        else:
            self._settling[_group(metric)] = ts
        return ready

    @property
    def next_due(self) -> float | None:
        """Return when settle has to be called next."""
        return min(self._settling.values()) + SETTLE_SECONDS if self._settling else None

    def settle(self, now: float) -> list[Item]:
        """Return the values that did not change any more."""
        due = [g for g, ts in self._settling.items() if now - ts >= SETTLE_SECONDS]
        return [self._item(group, self._settling.pop(group)) for group in due]

    def _item(self, group: str, ts: float) -> Item:
        metrics = BLOOD_PRESSURE if group == "blood_pressure" else (group,)
        reading_id = f"{group}@{utc(ts)}"
        return Item(
            self._source,
            reading_id,
            tuple(
                {
                    "id": reading_id,
                    "metric": metric,
                    "value": self._last[metric][0],
                    "unit": self._last[metric][1],
                    "start": local(ts, self._zone),
                }
                for metric in metrics
                if metric in self._last
            ),
        )
