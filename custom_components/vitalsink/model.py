"""Items that wait to be sent, and small helpers for time."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Any


@dataclass(frozen=True)
class Item:
    """One record for vitalsink. Readings that share an id are one record."""

    source: str
    id: str
    readings: tuple[dict[str, Any], ...] = ()
    workout: dict[str, Any] | None = None

    @property
    def key(self) -> str:
        """Identify the record on the server, where each kind has its own ids."""
        return f"{'workout' if self.workout else 'reading'}/{self.source}/{self.id}"

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        data: dict[str, Any] = {"source": self.source, "id": self.id}
        if self.workout:
            data["workout"] = self.workout
        else:
            data["readings"] = list(self.readings)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        """Read what was stored on disk."""
        return cls(data["source"], data["id"], tuple(data.get("readings", ())), data.get("workout"))


def local(ts: float, zone: tzinfo) -> str:
    """Return a time with the offset that decides its day."""
    return datetime.fromtimestamp(math.floor(ts), zone).isoformat()


def utc(ts: float) -> str:
    """Return a time for ids. It does not depend on the time zone of the home."""
    return datetime.fromtimestamp(math.floor(ts), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def number(state: str | None) -> float | None:
    """Return the number in a state, or None for anything else."""
    try:
        value = float(state)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    return value if math.isfinite(value) and abs(value) <= 1e9 else None
