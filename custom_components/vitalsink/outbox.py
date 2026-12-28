"""What waits to be sent, and the loop that sends it."""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import random
import re
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from homeassistant.core import callback

from .client import Answer, CertificateError, Client, ClientError
from .model import Item

_LOGGER = logging.getLogger(__name__)

MAX_ITEMS = 50_000
MAX_REFUSED = 500
MAX_READINGS = 500
MAX_WORKOUTS = 100
# Several entities of one device change at the same time. They go into one message.
GATHER_SECONDS = 5
FIRST_WAIT = 30
LONGEST_WAIT = 3600


class Problem(StrEnum):
    """Why nothing is sent at the moment."""

    NONE = "none"
    UNREACHABLE = "unreachable"
    CERTIFICATE = "certificate"
    CODE_NEEDED = "code_needed"
    FORMAT_OFF = "format_off"
    SERVER_ERROR = "server_error"


class Outbox:
    """Items in the order in which they came, one per record."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Go on from stored data."""
        data = data or {}
        self._items = {i.key: i for i in map(Item.from_dict, data.get("items", []))}
        self.refused: list[dict[str, Any]] = data.get("refused", [])
        self.dropped: int = data.get("dropped", 0)
        self.left_out: int = data.get("left_out", 0)
        self.last_sent: float | None = data.get("last_sent")

    def as_dict(self) -> dict[str, Any]:
        """Return what is stored on disk."""
        return {
            "items": [item.as_dict() for item in self._items.values()],
            "refused": self.refused,
            "dropped": self.dropped,
            "left_out": self.left_out,
            "last_sent": self.last_sent,
        }

    def __len__(self) -> int:
        """Return how many records wait."""
        return len(self._items)

    def __iter__(self) -> Any:
        """Go through the waiting records, oldest first."""
        return iter(self._items.values())

    def add(self, items: Iterable[Item]) -> int:
        """Add records. A newer version takes the place of the waiting one."""
        for item in items:
            self._items[item.key] = item
        over = len(self._items) - MAX_ITEMS
        for key in list(self._items)[: max(0, over)]:
            del self._items[key]
        self.dropped += max(0, over)
        return max(0, over)

    def next_items(self, most: int) -> list[Item]:
        """Return the oldest items that fit into one message."""
        source = None
        chosen: list[Item] = []
        readings = workouts = 0
        for item in self._items.values():
            if source is None:
                source = item.source
            if item.source != source:
                continue
            readings += len(item.readings)
            workouts += item.workout is not None
            if readings > MAX_READINGS or workouts > MAX_WORKOUTS or len(chosen) >= most:
                break
            chosen.append(item)
        return chosen

    def remove(self, items: Iterable[Item]) -> None:
        """Forget sent items, unless a newer version came in the meantime."""
        for item in items:
            if self._items.get(item.key) is item:
                del self._items[item.key]

    def refuse(self, item: Item, reason: str) -> None:
        """Set an item aside that the server does not take."""
        self.remove([item])
        self.refused = [r for r in self.refused if Item.from_dict(r["item"]).key != item.key]
        self.refused.append({"item": item.as_dict(), "reason": reason})
        self.refused = self.refused[-MAX_REFUSED:]

    def retry_refused(self) -> None:
        """Queue the refused items once more. A newer version that waits is better."""
        items = [Item.from_dict(r["item"]) for r in self.refused]
        self.refused = []
        self.add(item for item in items if item.key not in self._items)


def encode(items: list[Item], max_bytes: int) -> tuple[int, bytes]:
    """Return how many items fit into a message, and the message. Runs outside the event loop."""
    empty = {"format": "vitalsink-generic-1", "source": items[0].source}
    size = len(json.dumps(empty)) + 40
    count = 0
    for item in items:
        size += sum(len(json.dumps(r)) + 2 for r in item.readings)
        size += len(json.dumps(item.workout)) + 2 if item.workout else 0
        if count and size > max_bytes:
            break
        count += 1
    message: dict[str, Any] = dict(empty)
    if readings := [r for item in items[:count] for r in item.readings]:
        message["readings"] = readings
    if workouts := [item.workout for item in items[:count] if item.workout]:
        message["workouts"] = workouts
    return count, gzip.compress(json.dumps(message, separators=(",", ":")).encode(), 6)


def blamed(items: list[Item], position: str) -> Item | None:
    """Return the item that an answer such as "readings[3].metric" means."""
    match = re.match(r"(readings|workouts)\[(\d+)\]", position)
    if not match:
        return None
    if match[1] == "workouts":
        flat = [item for item in items if item.workout]
    else:
        flat = [item for item in items for _ in item.readings]
    index = int(match[2])
    return flat[index] if index < len(flat) else None


class Sender:
    """Sends what waits, one message after the other."""

    def __init__(
        self,
        outbox: Outbox,
        client: Client,
        max_bytes: int,
        changed: Callable[[], None],
        code_needed: Callable[[], None],
    ) -> None:
        """Call "changed" after each step, and "code_needed" when the token is refused."""
        self._outbox = outbox
        self._client = client
        self._max_bytes = max_bytes
        self._most = MAX_READINGS
        self._changed = changed
        self._code_needed = code_needed
        self._wake = asyncio.Event()
        self._hurry = asyncio.Event()
        self.problem = Problem.NONE

    @callback
    def wake(self) -> None:
        """Tell that something waits."""
        self._wake.set()

    @callback
    def hurry(self) -> None:
        """Try again at once."""
        self._hurry.set()
        self._wake.set()

    async def run(self) -> None:
        """Send until the token is refused or the task is cancelled."""
        wait = 0.0
        while True:
            if not len(self._outbox):
                self._wake.clear()
                await self._wake.wait()
            await self._pause(wait or GATHER_SECONDS)
            while len(self._outbox):
                problem, retry_after = await self._send_one()
                if problem is not self.problem:
                    _LOGGER.log(
                        logging.INFO if problem is Problem.NONE else logging.WARNING,
                        "Sending to vitalsink: %s, %d waiting",
                        "works" if problem is Problem.NONE else problem.replace("_", " "),
                        len(self._outbox),
                    )
                self.problem = problem
                self._changed()
                if problem is Problem.CODE_NEEDED:
                    self._code_needed()
                    return
                if problem is not Problem.NONE:
                    wait = min(max(FIRST_WAIT, wait * 2), LONGEST_WAIT)
                    # Many homes must not come back in the same second.
                    pause = max(retry_after or 0, wait * random.uniform(0.8, 1.2))  # noqa: S311
                    await self._pause(min(pause, LONGEST_WAIT))
                else:
                    wait = 0

    async def _pause(self, seconds: float) -> None:
        self._hurry.clear()
        try:
            async with asyncio.timeout(seconds):
                await self._hurry.wait()
        except TimeoutError:
            pass

    async def _send_one(self) -> tuple[Problem, float | None]:
        items = self._outbox.next_items(self._most)
        loop = asyncio.get_running_loop()
        # Leaves room, because the server counts bytes after decompression.
        count, body = await loop.run_in_executor(None, encode, items, self._max_bytes * 9 // 10)
        items = items[:count]
        try:
            answer = await self._client.upload(body)
        except CertificateError:
            return Problem.CERTIFICATE, None
        except ClientError:
            return Problem.UNREACHABLE, None
        return self._handle(items, answer), answer.retry_after

    def _handle(self, items: list[Item], answer: Answer) -> Problem:
        outbox = self._outbox
        if answer.status == 200:
            outbox.remove(items)
            outbox.last_sent = time.time()
            outbox.left_out += _count(answer.data.get("rejected"))
            unknown = answer.data.get("unknown")
            if isinstance(unknown, dict):
                outbox.left_out += sum(map(_count, unknown.values()))
            self._most = MAX_READINGS
            return Problem.NONE
        if answer.status == 401:
            return Problem.CODE_NEEDED
        if answer.status == 404:
            return Problem.FORMAT_OFF
        if answer.status in (413, 422):
            reason = str(answer.data.get("error", ""))[:200] or f"HTTP {answer.status}"
            position = str(answer.data.get("position", ""))
            guilty = blamed(items, position) if answer.status == 422 else None
            if guilty is None and len(items) == 1:
                guilty = items[0]
            if guilty is None:
                self._most = max(1, len(items) // 2)
            else:
                field = position.rpartition("].")[2] if "]." in position else ""
                outbox.refuse(guilty, f"{field} {reason}".strip())
            return Problem.NONE
        return Problem.SERVER_ERROR


def _count(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def when(ts: float | None) -> datetime | None:
    """Return a stored time for a sensor."""
    return datetime.fromtimestamp(ts, UTC) if ts else None
