"""Sends chosen Home Assistant data to a vitalsink server."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .actions import async_setup_actions
from .const import DOMAIN
from .runtime import Runtime, VitalsinkEntry, async_forget

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.EVENT, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions. They stay when no entry is loaded, and then say so."""
    async_setup_actions(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VitalsinkEntry) -> bool:
    """Start to listen and to send."""
    runtime = Runtime(hass, entry)
    await runtime.start()
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: VitalsinkEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VitalsinkEntry) -> bool:
    """Stop, and keep what waits."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: VitalsinkEntry) -> None:
    """Delete the queue and everything else on disk."""
    await async_forget(hass, entry.entry_id)
