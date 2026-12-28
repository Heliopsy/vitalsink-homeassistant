"""Everything that runs for one config entry."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.storage import Store

from .client import Client
from .const import CONF_MAX_BYTES, DOMAIN
from .convert import with_entity_renamed
from .model import Item
from .outbox import MAX_ITEMS, Outbox, Problem, Sender
from .sources import Source, create_source

type VitalsinkEntry = ConfigEntry[Runtime]

_SAVE_SECONDS = 15
_VERSION = 1


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    # Private, because health values wait in it. Atomic, because a power cut must not break it.
    return Store(hass, _VERSION, f"{DOMAIN}.{entry_id}", private=True, atomic_writes=True)


class Runtime:
    """Sources, queue and sender."""

    def __init__(self, hass: HomeAssistant, entry: VitalsinkEntry) -> None:
        """Prepare, but do nothing yet."""
        self.hass = hass
        self.entry = entry
        self.sources: dict[str, Source] = {}
        self.outbox = Outbox()
        self.listeners: list[Callable[[], None]] = []
        self._store = _store(hass, entry.entry_id)
        self._loaded = False
        self._gone: set[str] = set()
        self.sender: Sender

    async def start(self) -> None:
        """Load what is on disk and start to listen and to send."""
        data = await self._store.async_load() or {}
        self.outbox = Outbox(data.get("outbox"))
        for subentry in self.entry.subentries.values():
            stored = data.get("sources", {}).get(subentry.subentry_id, {})
            self.sources[subentry.subentry_id] = create_source(self, subentry, stored)
        client = Client(
            async_get_clientsession(self.hass),
            self.entry.data[CONF_URL],
            self.entry.data[CONF_TOKEN],
        )
        self.sender = Sender(
            self.outbox,
            client,
            self.entry.data[CONF_MAX_BYTES],
            self._changed,
            lambda: self.entry.async_start_reauth(self.hass),
        )
        self._loaded = True
        for source in self.sources.values():
            source.start()
        self.entry.async_create_background_task(
            self.hass, self.sender.run(), f"{DOMAIN} sender", eager_start=False
        )
        self._watch_entities()
        self._update_issues()

    async def stop(self) -> None:
        """Stop listening and write everything to disk."""
        for source in self.sources.values():
            source.stop()
        await self._store.async_save(self._data())

    def _data(self) -> dict[str, Any]:
        return {
            "outbox": self.outbox.as_dict(),
            "sources": {key: source.as_dict() for key, source in self.sources.items()},
        }

    @callback
    def save(self, *, at_once: bool = False) -> None:
        """Write to disk soon."""
        if self._loaded:
            self._store.async_delay_save(self._data, 0 if at_once else _SAVE_SECONDS)

    @callback
    def add(self, items: Iterable[Item]) -> None:
        """Queue records."""
        items = list(items)
        if not items:
            return
        self.outbox.add(items)
        self.sender.wake()
        self._changed()

    @property
    def room(self) -> int:
        """Return how many records still fit into the queue."""
        return MAX_ITEMS - len(self.outbox)

    @callback
    def _changed(self) -> None:
        self.save()
        self._update_issues()
        for listener in list(self.listeners):
            listener()

    @callback
    def _watch_entities(self) -> None:
        """Follow entities that get another id, and tell when one is deleted."""
        entities = {entity for source in self.sources.values() for entity in source.entities}
        if not entities:
            return
        self.entry.async_on_unload(
            async_track_entity_registry_updated_event(self.hass, entities, self._entity_updated)
        )
        if self.hass.is_running:
            registry = er.async_get(self.hass)
            self._gone = {
                entity
                for entity in entities
                if not self.hass.states.get(entity) and not registry.async_get(entity)
            }

    @callback
    def _entity_updated(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "remove":
            self._gone.add(event.data["entity_id"])
            self._update_issues()
        elif event.data["action"] == "update" and "old_entity_id" in event.data:
            old, new = event.data["old_entity_id"], event.data["entity_id"]
            for subentry in list(self.entry.subentries.values()):
                data = with_entity_renamed(subentry.data, old, new)
                if data != subentry.data:
                    self.hass.config_entries.async_update_subentry(self.entry, subentry, data=data)

    @callback
    def _update_issues(self) -> None:
        outbox = self.outbox
        self._issue("format_off", self.sender.problem is Problem.FORMAT_OFF, fixable=False)
        self._issue("entity_gone", len(self._gone), fixable=False)
        self._issue("refused", len(outbox.refused), fixable=True)
        self._issue("dropped", outbox.dropped, fixable=True)
        self._issue("left_out", outbox.left_out, fixable=True)

    @callback
    def _issue(self, key: str, count: int | bool, *, fixable: bool) -> None:
        issue_id = f"{key}_{self.entry.entry_id}"
        if not count:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        reasons = sorted({refused["reason"] for refused in self.outbox.refused})
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            data={"entry_id": self.entry.entry_id, "key": key},
            is_fixable=fixable,
            severity=ir.IssueSeverity.WARNING,
            translation_key=key,
            translation_placeholders={
                "name": self.entry.title,
                "count": str(int(count)),
                "reasons": "; ".join(reasons[:5]),
                "entities": ", ".join(sorted(self._gone)),
            },
        )

    @callback
    def settle_issue(self, key: str, *, again: bool = False) -> None:
        """Take the answer from a repair."""
        if key == "refused":
            if again:
                self.outbox.retry_refused()
                self.sender.wake()
            else:
                self.outbox.refused = []
        elif key == "dropped":
            self.outbox.dropped = 0
        elif key == "left_out":
            self.outbox.left_out = 0
        self._changed()


async def async_forget(hass: HomeAssistant, entry_id: str) -> None:
    """Delete what is on disk."""
    await _store(hass, entry_id).async_remove()
    for key in ("format_off", "entity_gone", "refused", "dropped", "left_out"):
        ir.async_delete_issue(hass, DOMAIN, f"{key}_{entry_id}")
