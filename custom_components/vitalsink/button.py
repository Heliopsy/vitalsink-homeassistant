"""Buttons to answer whose workout it was, and to send at once."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import ServerEntity, WorkoutEntity
from .runtime import VitalsinkEntry
from .sources import WorkoutSource

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VitalsinkEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the buttons."""
    runtime = entry.runtime_data
    async_add_entities([SendNowButton(runtime, "send_now")])
    for subentry_id, source in runtime.sources.items():
        if isinstance(source, WorkoutSource) and source.shared:
            async_add_entities(
                [AnswerButton(source, "mine"), AnswerButton(source, "not_mine")],
                config_subentry_id=subentry_id,
            )


class SendNowButton(ServerEntity, ButtonEntity):
    """Does not wait for the next attempt."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        """Send at once."""
        self.runtime.sender.hurry()


class AnswerButton(WorkoutEntity, ButtonEntity):
    """Answers for the oldest workout that waits."""

    @property
    def available(self) -> bool:
        """Return whether there is a question."""
        return bool(self.source.waiting)

    async def async_press(self) -> None:
        """Take the answer."""
        self.source.answer(self.translation_key == "mine")
