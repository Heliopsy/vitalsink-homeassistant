"""Repairs for data that was not taken."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """Return the flow for an issue."""
    return FixFlow(str((data or {})["entry_id"]), str((data or {})["key"]))


class FixFlow(RepairsFlow):
    """Asks what to do with refused records, and confirms the rest."""

    def __init__(self, entry_id: str, key: str) -> None:
        """Remember what this is about."""
        self._entry_id = entry_id
        self._key = key

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Choose the form."""
        if self._key == "refused":
            return self.async_show_menu(
                step_id="init",
                menu_options=["again", "discard"],
                description_placeholders=self._placeholders(),
            )
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Confirm that it was read."""
        if user_input is None:
            return self.async_show_form(
                step_id="confirm",
                data_schema=probatio.Schema({}),
                description_placeholders=self._placeholders(),
            )
        return self._settle(again=False)

    async def async_step_again(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Send the refused records again."""
        return self._settle(again=True)

    async def async_step_discard(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Delete the refused records."""
        return self._settle(again=False)

    def _placeholders(self) -> dict[str, str]:
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
        return (issue and issue.translation_placeholders) or {}

    def _settle(self, *, again: bool) -> RepairsFlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry and entry.state is ConfigEntryState.LOADED:
            entry.runtime_data.settle_issue(self._key, again=again)
        return self.async_create_entry(data={})
